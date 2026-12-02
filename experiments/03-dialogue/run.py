"""Build the teaching and evidence graphs, evaluate text-to-Cypher, or start the CLI."""

import argparse
import json
import sys
import uuid

from corpus import HERE, NORMAL, TARGET, records

sys.path.insert(0, str(HERE.parent))
from qa_common import Neo4j, TuGraph, chat, clean_query, edge, literal, node, readonly

GRAPH = "medical_dialogue_lab03"
KINDS = ("Disease", "Symptom", "Examination", "Drug")
LABELS = {
    *KINDS,
    *TARGET,
    "id",
    "name",
    "qa_id",
    "evidence",
    "scope",
    "total",
    "source",
    "answer",
}
SCHEMA = (
    "节点 Disease、Symptom、Examination、Drug，属性 name。"
    "Disease -[HAS_SYMPTOM]-> Symptom，Disease -[RECOMMENDS_EXAM]-> Examination，"
    "Disease -[ASKS_ABOUT]-> Drug。每条边有 qa_id。"
    "列表查询形式 MATCH (d:Disease {name:'演示病'})-[r:HAS_SYMPTOM]->(n:Symptom) RETURN n.name,r.qa_id 。"
    "HAS_SYMPTOM 表示症状或表现；RECOMMENDS_EXAM 表示检查；ASKS_ABOUT 表示问答提到的药品。没有科室关系。"
)
TESTS = [
    ("高血压有哪些症状？", [("头晕", "Q015"), ("脸红", "Q015")]),
    (
        "记录中糖尿病出现过哪些表现？",
        [(s, "Q007") for s in ("多饮", "多尿", "多食", "体重减轻")],
    ),
    ("高血压有什么检查？", [("血压测定", "Q012"), ("血压测定", "Q013")]),
    (
        "关于高血压的问答提到过哪些药品？",
        [
            (s, q)
            for s, q in (("党参", "Q001"), ("丹参片", "Q039"), ("乌鸡白凤丸", "Q016"))
        ],
    ),
    ("糖尿病涉及几种不同症状？", [(4,)]),
    ("提到头晕的疾病还提到了哪些检查？", [("血压测定", "Q012"), ("血压测定", "Q013")]),
    ("高血压属于哪个科室？", []),
]


def demo():
    db = TuGraph("medical_classroom_lab03")
    types = [*KINDS, "Department"]
    edges = {
        "HAS_SYMPTOM": ("Disease", "Symptom", ""),
        "USES_DRUG": ("Disease", "Drug", ""),
        "BELONGS_TO": ("Disease", "Department", ""),
        "REQUIRES_EXAM": ("Disease", "Examination", ""),
    }
    db.schema({k: "id name description" for k in types}, edges)
    groups = {
        "Disease": ["糖尿病", "示例疾病"],
        "Symptom": ["多饮", "多尿"],
        "Drug": ["课堂示例药"],
        "Department": ["课堂示例科"],
        "Examination": ["课堂检查甲", "课堂检查乙"],
    }
    for k, values in groups.items():
        for value in values:
            node(db, k, value, name=value, description="教学示例")
    for kind, disease, other in [
        ("HAS_SYMPTOM", "糖尿病", "多饮"),
        ("HAS_SYMPTOM", "糖尿病", "多尿"),
        ("USES_DRUG", "示例疾病", "课堂示例药"),
        ("BELONGS_TO", "示例疾病", "课堂示例科"),
        ("REQUIRES_EXAM", "示例疾病", "课堂检查甲"),
        ("REQUIRES_EXAM", "示例疾病", "课堂检查乙"),
    ]:
        edge(db, "Disease", disease, kind, edges[kind][1], other)
    counts = [
        db.query(q)[0][0]
        for q in ("MATCH (n) RETURN count(n)", "MATCH ()-[r]->() RETURN count(r)")
    ]
    rows = db.query(
        "MATCH (d:Disease {name:'糖尿病'})-[:HAS_SYMPTOM]->(s:Symptom) RETURN s.name"
    )
    if counts != [8, 6] or sorted(r[0] for r in rows) != ["多尿", "多饮"]:
        raise ValueError(f"Classroom verification failed: {counts} {rows}")
    return dict(nodes=counts[0], edges=counts[1], symptoms=sorted(rows))


def build(db, corpus):
    if isinstance(db, TuGraph):
        db.schema(
            {k: "id name" for k in KINDS},
            {k: ("Disease", v, "qa_id evidence scope") for k, v in TARGET.items()},
        )
    vertices, links = set(), set()
    for q, r in corpus.items():
        for word, kind in r["entities"]:
            value = NORMAL.get(word, word)
            vertices.add((kind, value))
        for left, kind, right in r["relations"]:
            links.add(
                (NORMAL.get(left, left), kind, NORMAL.get(right, right), q, r["text"])
            )
    for kind, value in sorted(vertices):
        node(db, kind, value, name=value)
    for a, k, b, q, text in sorted(links):
        edge(
            db,
            "Disease",
            a,
            k,
            TARGET[k],
            b,
            qa_id=q,
            evidence=text,
            scope="case_specific",
        )
    checked = set()
    for k, t in TARGET.items():
        rows = db.query(
            f"MATCH (a:Disease)-[r:{k}]->(b:{t}) RETURN a.name,b.name,r.qa_id,r.evidence"
        )
        checked.update((a, k, b, q, e) for a, b, q, e in rows)
    if checked != links:
        raise ValueError("Edge type, direction or provenance mismatch")
    for kind in KINDS:
        if {(kind, r[0]) for r in db.query(f"MATCH (n:{kind}) RETURN n.name")} != {
            v for v in vertices if v[0] == kind
        }:
            raise ValueError("Vertex mismatch")
    return dict(nodes=len(vertices), edges=len(links), evidence_verified=len(checked))


def neo4j_crud(db):
    key = literal("lab03-" + uuid.uuid4().hex)
    pattern = f"(n:CourseDemo {{id:{key}}})"
    db.query(f"CREATE (n:CourseDemo {{id:{key},name:'before'}})")
    try:
        before = db.query(f"MATCH {pattern} RETURN n.name")
        after = db.query(f"MATCH {pattern} SET n.name='after' RETURN n.name")
    finally:
        db.query(f"MATCH {pattern} DELETE n")
    remaining = db.query(f"MATCH {pattern} RETURN count(n)")
    if (before, after, remaining) != ([["before"]], [["after"]], [[0]]):
        raise ValueError("Neo4j CRUD failed")
    return dict(created=before, updated=after, remaining=remaining)


def keyword(question):
    disease = next((d for d in ("糖尿病", "高血压") if d in question), None)
    for term, kind in (
        ("症状", "HAS_SYMPTOM"),
        ("检查", "RECOMMENDS_EXAM"),
        ("药品", "ASKS_ABOUT"),
    ):
        if disease and term in question:
            return (
                f"MATCH (d:Disease {{name:{literal(disease)}}})-[r:{kind}]->(n:{TARGET[kind]}) "
                "RETURN n.name,r.qa_id"
            )
    return "NO_EVIDENCE"


def planned(db, question):
    intents = [
        "symptoms",
        "tests",
        "mentioned_drugs",
        "tests_via_symptom",
        "unsupported",
    ]
    schema = {
        "type": "object",
        "properties": {
            "intent": {"type": "string", "enum": intents},
            "entity": {"type": "string"},
        },
        "required": ["intent", "entity"],
        "additionalProperties": False,
    }
    prompt = (
        "把用户问题转换成查询计划。symptoms=疾病的症状或表现；tests=疾病的检查；"
        "mentioned_drugs=语料提到的药；tests_via_symptom=从某个症状找疾病，再查检查。"
        "查科室、剂量、治疗方案或不在范围的问题选unsupported。entity逐字复制问题里的疾病或症状。"
    )
    generated, usage = chat(prompt, question, max_tokens=80, schema=schema)
    plan = json.loads(generated)
    intent, key = plan["intent"], plan["entity"]
    # The evidence graph has no department, dosage or treatment recommendation edges.
    if any(
        term in question
        for term in ("科室", "哪个科", "剂量", "用量", "治疗方案", "能否替换")
    ):
        return "NO_EVIDENCE", usage
    if intent == "unsupported" or not key or key not in question:
        return "NO_EVIDENCE", usage
    if intent == "tests_via_symptom":
        start = f"MATCH (s:Symptom {{name:{literal(key)}}})<-[:HAS_SYMPTOM]-(d:Disease)"
        relation = "RECOMMENDS_EXAM"
    else:
        start = f"MATCH (d:Disease {{name:{literal(key)}}})"
        relation = {
            "symptoms": "HAS_SYMPTOM",
            "tests": "RECOMMENDS_EXAM",
            "mentioned_drugs": "ASKS_ABOUT",
        }[intent]
    count = any(k in question for k in ("几种", "多少", "数量"))
    result = "count(DISTINCT n.name)" if count else "DISTINCT n.name,r.qa_id"
    return start + f"-[r:{relation}]->(n:{TARGET[relation]}) RETURN " + result, usage


def ask(db, question, mode="schema"):
    if mode == "keyword":
        generated, usage = keyword(question), {}
    elif mode == "planned":
        generated, usage = planned(db, question)
    else:
        instruction = (
            "把问题翻译成一条 Cypher，只输出语句。列表返回目标名称、关系来源编号两列；"
            "计数只返回数字。无对应关系只输出 NO_EVIDENCE。"
        )
        if mode == "schema":
            instruction += SCHEMA
        if any(k in question for k in ("几种", "多少", "数量")):
            instruction += "本题只 RETURN count(DISTINCT n.name)，只返回一个数字。"
        else:
            instruction += (
                "列举类问题严格只返回两列：目标属性和来源编号。不添加统计列。"
            )
        generated, usage = chat(instruction, question, max_tokens=155)
    query = clean_query(generated)
    if query == "NO_EVIDENCE":
        return dict(query=query, rows=[], status="abstain", usage=usage)
    try:
        q = readonly(query, LABELS)
        return dict(query=q, rows=db.query(q), status="executed", usage=usage)
    except (ValueError, KeyError) as error:
        return dict(
            query=query, rows=[], status="rejected", error=str(error)[:220], usage=usage
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ask")
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--neo4j", action="store_true")
    parser.add_argument(
        "--mode", choices=("schema", "plain", "keyword", "planned"), default="planned"
    )
    args = parser.parse_args()
    corpus = records()
    db = Neo4j() if args.neo4j else TuGraph(GRAPH)
    if args.interactive or args.ask:
        while True:
            question = args.ask or input("问题（exit 结束）> ").strip()
            if question == "exit":
                break
            result = ask(db, question, args.mode)
            result["sources"] = {
                v: corpus[v]["text"]
                for row in result["rows"]
                for v in row
                if isinstance(v, str) and v in corpus
            }
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if args.ask:
                break
        return
    report = dict(
        classroom=demo(),
        graph=build(db, corpus),
        connection=db.query("RETURN 1 AS ok"),
        neo4j_graph=build(Neo4j(), corpus),
        neo4j_crud=neo4j_crud(Neo4j()),
        runs={},
    )
    for mode in ("keyword", "plain", "schema", "planned"):
        rows = []
        for question, expected in TESTS:
            result = ask(db, question, mode)
            result["correct"] = result["status"] != "rejected" and {
                tuple(r) for r in result["rows"]
            } == set(expected)
            rows.append(dict(question=question, expected=expected, **result))
        report["runs"][mode] = rows
        print(mode, sum(r["correct"] for r in rows), "/", len(rows), flush=True)
    example = next(
        (r for r in report["runs"]["schema"] if r["correct"] and r["rows"]), None
    )
    if example:
        other = Neo4j().query(example["query"])
        if sorted(other) != sorted(example["rows"]):
            raise ValueError("Cross-database example differs")
        report["both_databases"] = dict(
            question=example["question"], query=example["query"], rows=other
        )
    (HERE / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
