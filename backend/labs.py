"""Connect the web application to the same graphs and algorithms as the CLI."""

import importlib.util
import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from threading import Lock
from uuid import uuid4

import numpy as np
from fastapi import HTTPException

HERE = Path(__file__).resolve().parents[1] / "experiments"
sys.path.insert(0, str(HERE))
from qa_common import Neo4j, TuGraph, literal


def load(folder):
    path = HERE / folder
    sys.path.insert(0, str(path))
    spec = importlib.util.spec_from_file_location(folder, path / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sample = load("01-tugraph")
analysis = load("02-graph-analysis")
dialogue = load("03-dialogue")
trials = load("04-trials")
from prepare_sider import fetch_inputs
from sider_graph import connect, import_verified
import auto_graph
import auto_qa
from adaptive import adaptive_answer

GRAPHS = {1: sample.GRAPH, 2: analysis.GRAPH, 3: dialogue.GRAPH, 4: "registry_lab04"}
write_lock = Lock()
# Additional interactive scope guard. Keep the frozen offline comparison intact.
OUTSIDE_TITLE_SEARCH = re.compile(
    r"(?:吃|服|用|注射)(?:药|用)?(?:多少(?!种|类)|几(?:片|次|毫克|粒))"
    r"|(?:什么|哪些|为何|为什么|怎么).{0,12}(?:引起|导致|诱发|会得)"
    r"|(?:引起|导致|诱发)的|每.{0,6}万人|新增多少例|花费|费用|预算|准备多少钱"
)


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


@lru_cache
def registry():
    studies = read_json(trials.HERE / "snapshot.json")["studies"]
    return trials.Index(studies), {s["id"]: s for s in studies}


def ask(req):
    if req.lab == 3 and req.dataset == "auto":
        if req.backend != "tugraph":
            raise HTTPException(400, "自动语料图位于 TuGraph，双库比较请切换到参考图。")
        if OUTSIDE_TITLE_SEARCH.search(req.question):
            return dict(dataset="auto", status="abstain", query="NO_EVIDENCE", route="blocked",
                        rows=[], sources={}, reason="这里只能检索问答标题中的共同提及，无法判断病因、剂量、发生率或费用。")
        db = TuGraph(auto_graph.GRAPH)
        if req.mode == "adaptive":
            return adaptive_answer(db, req.question)
        return auto_qa.answer(db, req.question, req.mode)
    db = Neo4j() if req.backend == "neo4j" else TuGraph(GRAPHS[req.lab])
    if req.lab == 4:
        return trials.agent(db, *registry(), req.question)
    out = dialogue.ask(db, req.question, req.mode)
    out["dataset"] = "reference"
    corpus = dialogue.records()
    out["sources"] = {
        v: corpus[v]["text"]
        for row in out["rows"]
        for v in row
        if isinstance(v, str) and v in corpus
    }
    return out


def dialogue_overview():
    quality = read_json(auto_graph.QUALITY)
    report = read_json(dialogue.HERE / "auto_results.json")
    if report["protocol"]["graph_sha256"] != quality["graph_sha256"]:
        raise HTTPException(409, "评测图版本不一致，请重新评测")
    experiment = dialogue.HERE / "generalization.json"
    comparison = read_json(experiment) if experiment.exists() else {}
    paired = dialogue.HERE / "robustness.json"
    control = read_json(paired) if paired.exists() else {}
    summary = control.get("summary", {})
    consistent = control.get("protocol") == report["protocol"] and all(
        summary.get(mode, {}).get("original_48") == report["summary"]["correct"].get(mode)
        for mode in ("planned", "guided")
    )
    return {
        "samples": [
            "癫痫相关标题出现了哪些检查？",
            "高血压问答共提到几种不同症状？",
            "先找提及脸红的疾病，再查这些病名相关的检查。",
            "高血压应该挂什么科？",
            "光看题目，问消化不良的人还说过自己有什么不舒服的地方？",
        ],
        "graph": quality["graph"],
        "quality": quality["quality"],
        "evaluation": report["summary"],
        "robustness": summary if consistent else None,
        "generalization": (comparison["summary"]
                           if comparison.get("baseline") == report["protocol"] else None),
    }


def import_lab(lab):
    with write_lock:
        if lab == 1:
            fetch_inputs()
            config = read_json(sample.HERE / "import.json")
            return {
                "counts": sample.run(config, sample.prepare(config), import_only=True)
            }
        if lab == 2:
            data = import_verified(connect())
            return {"counts": {key: len(values) for key, values in data.items()}}
        if lab == 3:
            dialogue.demo()
            corpus = dialogue.records()
            automatic, _ = auto_graph.extract()
            tables, _ = auto_graph.build(TuGraph(auto_graph.GRAPH), automatic)
            return {"counts": {
                "TuGraph 自动图": auto_graph.count_graph(tables),
                "TuGraph 参考图": dialogue.build(TuGraph(dialogue.GRAPH), corpus),
                "Neo4j 参考图": dialogue.build(Neo4j(), corpus),
            }}
        studies = list(registry()[1].values())
        return {
            "counts": {
                "TuGraph 时间事件": trials.populate(TuGraph(GRAPHS[4]), studies),
                "Neo4j 时间事件": trials.populate(Neo4j(), studies),
            }
        }


def train():
    if not write_lock.acquire(blocking=False):
        raise HTTPException(409, "已有数据处理任务正在进行，请稍后再试")
    try:
        return analysis.main(save_report=False)
    finally:
        write_lock.release()


def counts(lab):
    try:
        db = TuGraph(GRAPHS[lab])
        nodes = db.query("MATCH (n) RETURN count(n)")[0][0]
        edges = db.query("MATCH ()-[r]->() RETURN count(r)")[0][0]
        return {"nodes": nodes, "edges": edges}
    except (OSError, ValueError, KeyError, RuntimeError):
        return None


def drugs(lab):
    return TuGraph(GRAPHS[lab]).query(
        "MATCH (d:Drug) RETURN d.id,d.name ORDER BY d.name"
    )


def explore(drug):
    db = TuGraph(sample.GRAPH)
    query = (
        "MATCH (d:Drug {id:" + literal(drug) + "})-[:LISTS]->(r:Reaction) "
        "RETURN r.id,r.name ORDER BY r.name"
    )
    reactions = db.query(query)
    if not reactions:
        raise HTTPException(404, "样本图中没有该药品的关联")
    return {
        "query": query,
        "reactions": reactions,
        "ranking": db.query(sample.RANKING),
        "ranking_query": sample.RANKING,
    }


def algorithm(method, drug):
    db = TuGraph(analysis.GRAPH)
    if method == "pagerank":
        query = read_json(analysis.HERE / "results.json")["native_pagerank"]["query"]
        return {"query": query, "rows": db.query(query)}
    path = analysis.OUTPUT / "embeddings.npz"
    if not path.exists():
        raise HTTPException(409, "请先按实验二复现步骤训练 Node2Vec 向量")
    lookup = dict(db.query("MATCH (d:Drug) RETURN d.id,d.name"))
    with np.load(path, allow_pickle=False) as saved:
        keys = saved["ids"].tolist()
        vectors = saved["vectors"]
    ids = [k for k in keys if k in lookup]
    if ids != keys[: len(lookup)] or drug not in ids:
        raise HTTPException(409, "药品编号与向量索引不匹配，请核对实验二数据")
    matrix = vectors[: len(ids)]
    index = ids.index(drug)
    norms = np.linalg.norm(matrix, axis=1)
    scores = (matrix @ matrix[index]) / (norms * norms[index])
    top = [i for i in np.argsort(-scores, kind="stable") if i != index][:5]
    statements = []

    def neighbors(key):
        query = (
            "MATCH (d:Drug {id:" + literal(key) + "})-[:LISTS]->(r:Reaction) "
            "RETURN r.id,r.name"
        )
        statements.append(query)
        return dict(db.query(query))

    anchor = neighbors(drug)
    rows = []
    for i in top:
        other = neighbors(ids[i])
        shared = anchor.keys() & other.keys()
        rows.append(
            [
                ids[i],
                lookup[ids[i]],
                float(scores[i]),
                len(shared),
                len(shared) / len(anchor.keys() | other.keys()),
                sorted(anchor[k] for k in shared),
            ]
        )
    return {"query": "\n\n".join(statements), "rows": rows, "anchor": lookup[drug]}


def workspace(uid, edit=None):
    # Keep editable examples out of both source-verified SIDER graphs.
    with write_lock:
        db = TuGraph("teaching_workspace")
        db.schema(
            {"Drug": "id name owner", "Reaction": "id name owner"},
            {"LISTS": ("Drug", "Reaction", "note")},
        )
        owner = str(uid)
        operations = []
        if edit:
            data = edit
            label = data.kind

            def owned(kind, key, alias):
                pattern = f"({alias}:{kind} {{id:{literal(key)}}})"
                if db.query(f"MATCH {pattern} RETURN {alias}.owner") != [[owner]]:
                    raise HTTPException(404, "未找到当前用户的节点")
                return pattern

            if data.action in ("rename", "remove"):
                node = owned(label, data.key, "d")
            if data.action in ("link", "note", "unlink"):
                ends = (
                    owned("Drug", data.key, "d"),
                    owned("Reaction", data.target, "r"),
                )
                rel = ends[0] + "-[e:LISTS]->" + ends[1]
            value = literal(data.value.strip())
            if data.action in ("create", "rename") and not data.value.strip():
                raise HTTPException(400, "请填写实体名称")
            if data.action == "create":
                key = uuid4().hex
                query = f"CREATE (d:{label} {{id:'{key}',owner:'{owner}',name:{value}}}) RETURN d.id"
            elif data.action == "rename":
                query = f"MATCH {node} SET d.name={value} RETURN d.id"
            elif data.action == "remove":
                if db.query(f"MATCH {node}-[e]-() RETURN count(e)") != [[0]]:
                    raise HTTPException(409, "请先移除该节点的关联")
                query = f"MATCH {node} DELETE d"
            elif data.action == "link":
                if db.query(f"MATCH {rel} RETURN e.note"):
                    raise HTTPException(409, "该关联已存在")
                query = (
                    f"MATCH {ends[0]}, {ends[1]} CREATE (d)-[e:LISTS {{note:{value}}}]->(r) "
                    "RETURN d.id"
                )
            elif data.action == "note":
                query = f"MATCH {rel} SET e.note={value} RETURN d.id"
            else:
                query = f"MATCH {rel} DELETE e"
            operations.append(query)
            rows = db.query(query)
            if not rows or (
                data.action in ("remove", "unlink")
                and "deleted 0 vertices, deleted 0 edges" in str(rows)
            ):
                raise HTTPException(409, "目标不存在，请刷新后重试")
        result = {"query": "\n".join(operations)}
        for label in ("Drug", "Reaction"):
            result[label] = db.query(
                f"MATCH (n:{label} {{owner:'{owner}'}}) RETURN n.id,n.name ORDER BY n.name"
            )
        result["links"] = db.query(
            f"MATCH (d:Drug {{owner:'{owner}'}})-[e:LISTS]->(r:Reaction {{owner:'{owner}'}}) "
            "RETURN d.id,r.id,e.note,d.name,r.name"
        )
        return result
