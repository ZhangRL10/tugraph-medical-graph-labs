"""Temporal GraphRAG on a frozen ClinicalTrials.gov cohort, with dual database evaluation."""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from langchain_core.runnables import RunnableLambda
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from qa_common import Neo4j, TuGraph, chat, edge, node, readonly, short_id

VERTICES = {
    "Trial": "id name",
    "Condition": "id name",
    "Intervention": "id name",
    "Milestone": "id name",
}
EDGES = {
    "STUDIES": ("Trial", "Intervention", ""),
    "ENROLLS": ("Trial", "Condition", ""),
    "HAS_EVENT": ("Trial", "Milestone", "date year status"),
}
TOKENS = {*VERTICES, *EDGES, "id", "date", "year", "status", "name"}
CASES = [
    ("2020年实际主要完成、使用短信干预的试验有哪些？", ["NCT04243174"]),
    ("2021年实际主要完成、研究手球训练的试验有哪些？", ["NCT05015946"]),
    ("2022年实际主要完成、研究口服司美格鲁肽的试验有哪些？", ["NCT04524832"]),
    ("2019年实际主要完成、研究口服司美格鲁肽的试验有哪些？", []),
]
HELD_OUT = [
    ("2020年主要完成、关于连续葡萄糖监测的研究？", ["NCT03620357"]),
    ("2021年主要完成、探讨延长睡眠的研究？", ["NCT03596983"]),
    ("2022年主要完成、研究肉毒毒素的试验？", ["NCT03991299"]),
]
# Auditable Chinese/English query expansion. Values describe concepts, never registry IDs.
GLOSSARY = {
    "短信": "SMS messaging text messages",
    "手球": "handball exercise",
    "司美格鲁肽": "semaglutide",
    "口服": "oral",
    "睡眠": "sleep",
    "葡萄糖": "glucose",
    "监测": "monitoring",
    "肉毒毒素": "botulinum toxin Botox",
    "胰岛素": "insulin",
    "饮食": "diet",
    "运动": "exercise",
    "体重": "weight",
    "安慰剂": "placebo",
}
REGISTRY = "https://clinicaltrials.gov/study/"


def populate(db, studies):
    if isinstance(db, TuGraph):
        db.schema(VERTICES, EDGES)
    for key in ("start", "primary"):
        node(db, "Milestone", key, name=key)
    for s in studies:
        node(db, "Trial", s["id"], name=s["title"])
        for kind, field, rel in (
            ("Condition", "conditions", "ENROLLS"),
            ("Intervention", "interventions", "STUDIES"),
        ):
            for name in sorted(set(s[field])):
                key = short_id(name)
                node(db, kind, key, name=name)
                edge(db, "Trial", s["id"], rel, kind, key)
        for field in ("start", "primary"):
            event = s[field]
            if event.get("date"):
                date = event["date"]
                edge(
                    db,
                    "Trial",
                    s["id"],
                    "HAS_EVENT",
                    "Milestone",
                    field,
                    date=date,
                    year=date[:4],
                    status=event["type"],
                )
    rows = db.query(
        "MATCH (t:Trial)-[e:HAS_EVENT]->(m:Milestone) RETURN t.id,m.id,e.date,e.status"
    )
    expected = {
        (s["id"], k, s[k]["date"], s[k]["type"])
        for s in studies
        for k in ("start", "primary")
        if s[k].get("date")
    }
    if len(rows) != len(expected) or set(map(tuple, rows)) != expected:
        raise ValueError("Temporal graph failed snapshot check")
    for kind, field, rel in (
        ("Condition", "conditions", "ENROLLS"),
        ("Intervention", "interventions", "STUDIES"),
    ):
        actual = db.query(f"MATCH (t:Trial)-[:{rel}]->(v:{kind}) RETURN t.id,v.name")
        wanted = {(s["id"], name) for s in studies for name in s[field]}
        if len(actual) != len(wanted) or set(map(tuple, actual)) != wanted:
            raise ValueError(f"Snapshot mismatch for {rel}")
    return len(rows)


class Index:
    def __init__(self, studies):
        self.chunks = []
        for s in studies:
            for field in ("title", "summary", "interventions"):
                value = s[field]
                self.chunks.append(
                    (
                        s["id"],
                        field,
                        value if isinstance(value, str) else " | ".join(value),
                    )
                )
        self.tf = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        matrix = self.tf.fit_transform([c[2] for c in self.chunks])
        self.svd = TruncatedSVD(n_components=32, random_state=42)
        self.vectors = normalize(self.svd.fit_transform(matrix))

    def search(self, terms):
        query = normalize(self.svd.transform(self.tf.transform([terms])))
        scores = self.vectors @ query[0]
        ranked = {}
        for i in np.argsort(-scores, kind="stable"):
            key, field, text = self.chunks[i]
            ranked.setdefault(
                key, dict(id=key, field=field, text=text, score=float(scores[i]))
            )
        return list(ranked.values())


def call(state, prompt, text, limit, schema=None):
    # A byte is a conservative upper bound per UTF-8 token of these inputs.
    bound = len((prompt + text).encode()) + 128 + limit
    if state["tokens"] + bound > state["budget"]:
        raise ValueError("Token budget exhausted before model call")
    reply, usage = chat(prompt, text, max_tokens=limit, schema=schema)
    state["tokens"] += usage["total_tokens"]
    if state["tokens"] > state["budget"]:
        raise ValueError("Token budget exhausted")
    return reply


def agent(db, index, by_id, question, inject=False, budget=5000):
    state = dict(question=question, tokens=0, budget=budget, trace=[])

    def plan(s):
        if "预计" in s["question"] or "预计完成" in s["question"]:
            raise ValueError("当前登记窗口仅覆盖标为 ACTUAL 的主要完成日期")
        dates = re.findall(r"\b(?:19|20)\d{2}(?!\d)", s["question"], re.ASCII)
        if not dates:
            raise ValueError("问题需要给出一个年份或年份区间")
        s["start"], s["end"] = min(dates), max(dates)
        s["model_terms"] = call(
            s,
            "提取干预主题并翻译为英文检索词，只输出1至6个英文词；忽略年份、研究、试验。"
            "例：瑜伽干预 → yoga exercise",
            s["question"],
            35,
        )
        s["terms"] = " ".join(
            [s["model_terms"]]
            + [en for zh, en in GLOSSARY.items() if zh in s["question"]]
        )
        s["trace"].append("plan")
        return s

    def retrieve(s):
        s["ranked"] = index.search(s["terms"])
        a, b = s["start"], s["end"]
        example = (
            "MATCH (t:Trial)-[e:HAS_EVENT]->(m:Milestone {id:'primary'}) "
            "WHERE e.year >= '2017' AND e.year <= '2018' AND e.status = 'ACTUAL' RETURN t.id"
        )
        prompt = (
            "生成 Cypher，只输出查询。仿照此查询，替换两个年份；务必保留字段和方向。"
            + example
        )
        expected = {
            k
            for k, v in by_id.items()
            if a <= v["primary"]["date"][:4] <= b and v["primary"]["type"] == "ACTUAL"
        }
        message = f"开始年份 {a}，结束年份 {b}。"
        s["attempts"] = []
        for attempt in range(2):
            generated = call(s, prompt, message, 145)
            if inject and attempt == 0:
                generated = (
                    generated.replace("HAS_EVENT", "INVALID_EVENT")
                    if "HAS_EVENT" in generated
                    else "MATCH INVALID_EVENT"
                )
            try:
                query = readonly(generated, TOKENS)
                rows = db.query(query)
                if any(len(r) != 1 for r in rows) or {r[0] for r in rows} != expected:
                    raise ValueError(
                        "Returned study IDs disagree with the time window in the snapshot"
                    )
                s["attempts"].append(dict(query=query, verified=True))
                s["graph_ids"] = sorted({r[0] for r in rows})
                break
            except ValueError as err:
                s["attempts"].append(dict(query=generated, error=str(err)[:160]))
                message = (
                    f"修复这条查询：{generated[:500]}。错误：{str(err)[:100]}。"
                    f"边名为 HAS_EVENT，状态值为 ACTUAL，开始年份 {a}，结束年份 {b}。只输出修复后的语句。"
                )
        else:
            s["graph_ids"] = []
            s["failure"] = "query_retry_limit"
        s["trace"].append("query")
        return s

    def validate(s):
        eligible = set(s["graph_ids"])
        candidates = [
            row for row in s["ranked"] if row["id"] in eligible and row["score"] >= 0.25
        ][:3]
        s["vector_only"] = [
            row["id"] for row in s["ranked"][:3] if row["score"] >= 0.25
        ]
        s["hybrid_candidates"] = [row["id"] for row in candidates]
        s["candidates"] = candidates
        s["trace"].append("validate")
        return s

    def report(s):
        candidates = s.pop("candidates")
        s["answers"] = []
        if candidates:
            context = "\n".join(
                f"{r['id']} | primary {by_id[r['id']]['primary']['date']} ACTUAL | "
                f"{r['field']} | {r['text'][:150]} | {by_id[r['id']]['title'][:100]}"
                for r in candidates
            )
            schema = {
                "type": "object",
                "properties": {
                    "sources": {
                        "type": "array",
                        "items": {"type": "string", "enum": s["hybrid_candidates"]},
                    }
                },
                "required": ["sources"],
                "additionalProperties": False,
            }
            selection = call(
                s,
                "Identify the matching studies. Return their registry IDs in sources. "
                "Use only the supplied evidence. If unrelated, return an empty list.",
                s["terms"] + "\n" + context,
                100,
                schema,
            )
            ids = set(json.loads(selection)["sources"])
            if ids - set(s["hybrid_candidates"]):
                s["failure"] = "unsupported_citation"
            else:
                for r in candidates:
                    if r["id"] in ids:
                        study = by_id[r["id"]]
                        s["answers"].append(
                            dict(
                                **r,
                                title=study["title"],
                                primary=study["primary"],
                                interventions=study["interventions"],
                                url=REGISTRY + r["id"],
                            )
                        )
        s["trace"].append("report")
        s.pop("ranked")
        return s

    chain = (
        RunnableLambda(plan)
        | RunnableLambda(retrieve)
        | RunnableLambda(validate)
        | RunnableLambda(report)
    )
    return chain.invoke(state)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--ask")
    cli.add_argument("--interactive", action="store_true")
    cli.add_argument("--backend", choices=["neo4j", "tugraph"], default="tugraph")
    args = cli.parse_args()
    snap = json.loads((HERE / "snapshot.json").read_text(encoding="utf-8"))
    studies = snap["studies"]
    by_id = {s["id"]: s for s in studies}
    index = Index(studies)
    if args.ask or args.interactive:
        db = Neo4j() if args.backend == "neo4j" else TuGraph("registry_lab04")
        while True:
            q = args.ask or input("登记检索（exit 结束）> ").strip()
            if q == "exit":
                break
            print(json.dumps(agent(db, index, by_id, q), ensure_ascii=False, indent=2))
            if args.ask:
                break
        return
    report = dict(studies=len(studies), chunks=len(index.chunks), backends={})
    for name, db in [("tugraph", TuGraph("registry_lab04")), ("neo4j", Neo4j())]:
        count = populate(db, studies)
        runs = []
        for question, gold in CASES + HELD_OUT:
            result = agent(db, index, by_id, question)
            actual = [r["id"] for r in result["answers"]]
            runs.append(
                dict(
                    gold=gold,
                    exact=not result.get("failure") and set(actual) == set(gold),
                    **result,
                )
            )
            print(name, question, actual, flush=True)
        report["backends"][name] = dict(events=count, runs=runs)
    report["retry_demo"] = agent(Neo4j(), index, by_id, CASES[0][0], inject=True)
    try:
        agent(Neo4j(), index, by_id, CASES[0][0], budget=50)
    except ValueError as err:
        if "budget" not in str(err):
            raise
        report["budget_demo"] = {"budget": 50, "spent": 0, "stop": str(err)}
    for a, b in zip(
        report["backends"]["tugraph"]["runs"], report["backends"]["neo4j"]["runs"]
    ):
        if a["graph_ids"] != b["graph_ids"]:
            raise ValueError("Different temporal candidates across databases")
    (HERE / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
