"""Development-only test: have Qwen write Cypher given its own semantic prediction."""
import argparse
import json
from collections import Counter

from auto_graph import GRAPH, HERE, TuGraph, build, export, extract
from auto_qa import DIRECT, SCHEMA, EXAMPLES, chat, clean_query, execute, terms
from benchmark import load_cases, score
from generalization import REPORT, fingerprint

OUTPUT = HERE / "generation_probe.json"
COUNT_EXAMPLE = """
示例病的标题共问到多少种药品
MATCH (d:Disease {name:'示例病'})-[r:ASKS_ABOUT]->(n:Drug) RETURN count(DISTINCT n.name)
"""
# No compiled query, graph rows, reference intent or question ID is sent to the writer.
DESCRIPTION = {
    "symptoms": "由疾病经 MENTIONS_SYMPTOM 到 Symptom",
    "exams": "由疾病经 MENTIONS_EXAM 到 Examination",
    "drugs": "由疾病经 ASKS_ABOUT 到 Drug",
    "reverse": "从症状沿 MENTIONS_SYMPTOM 反向到 Disease",
    "via": "从症状沿 MENTIONS_SYMPTOM 反向找疾病，再沿 MENTIONS_EXAM 查检查",
}


def write(db, text, intent, decision):
    if intent not in DESCRIPTION:
        return execute(db, "NO_EVIDENCE")
    (name, kind), = terms(text)
    summary = ("只返回去重数量，不返回编号" if decision.startswith("计数") else
               "返回结果名及对应来源编号，不要统计")
    request = f"{text}\n起点类型 {kind}，name='{name}'。路径：{DESCRIPTION[intent]}。{decision}，{summary}。"
    raw, usage = chat(DIRECT + SCHEMA + EXAMPLES + COUNT_EXAMPLE, request, max_tokens=155)
    result = execute(db, clean_query(raw))
    return dict(result, usage=usage, rows=sorted(result["rows"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rescore", action="store_true")
    args = parser.parse_args()
    records, _ = extract()
    cases = load_cases(records)
    first_pass = json.loads(REPORT.read_text(encoding="utf8"))
    decisions = first_pass["runs"]["original"]["semantic"]
    if args.rescore:
        saved = json.loads(OUTPUT.read_text(encoding="utf8"))
        batch = saved["runs"]
    else:
        db = TuGraph(GRAPH)
        build(db, records, verify=True)
        batch = []
        for q, out in zip(cases, decisions, strict=True):
            if q["id"] != out["id"]:
                raise ValueError("Misaligned predictions")
            row = write(db, q["question"], out.get("model_intent"), out.get("decision"))
            batch.append(dict(id=q["id"], **row))
            if len(batch) % 12 == 0:
                print(len(batch), "completed", flush=True)
    correct = []
    for q, row in zip(cases, batch, strict=True):
        if q["id"] != row["id"]:
            raise ValueError("Misaligned query")
        if score(q, row):
            correct.append(q["id"])
    report = dict(baseline=first_pass["baseline"], scope="original",
                  first_pass=[(r.get("decision") or "blocked") for r in decisions],
                  writer_version=fingerprint(HERE / "generation_probe.py"),
                  summary=dict(correct=len(correct), total=len(cases), correct_ids=correct,
                               calls=sum(bool(r.get("usage")) for r in batch),
                               statuses=dict(Counter(r["status"] for r in batch))),
                  runs=batch)
    if args.rescore:
        if saved != report:
            raise ValueError("Archived writer results do not match")
    else:
        export(OUTPUT, report)
    print(report["summary"])


if __name__ == "__main__":
    main()
