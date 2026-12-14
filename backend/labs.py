"""Connect the web application to the same graphs and algorithms as the CLI."""

import importlib.util
import json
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

GRAPHS = {1: sample.GRAPH, 2: analysis.GRAPH, 3: dialogue.GRAPH, 4: "registry_lab04"}
write_lock = Lock()


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


@lru_cache
def registry():
    studies = read_json(trials.HERE / "snapshot.json")["studies"]
    return trials.Index(studies), {s["id"]: s for s in studies}


def ask(req):
    db = Neo4j() if req.backend == "neo4j" else TuGraph(GRAPHS[req.lab])
    if req.lab == 4:
        return trials.agent(db, *registry(), req.question)
    out = dialogue.ask(db, req.question, req.mode)
    corpus = dialogue.records()
    out["sources"] = {
        v: corpus[v]["text"]
        for row in out["rows"]
        for v in row
        if isinstance(v, str) and v in corpus
    }
    return out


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
            return {
                "counts": {
                    name: dialogue.build(db, corpus)
                    for name, db in [
                        ("TuGraph", TuGraph(dialogue.GRAPH)),
                        ("Neo4j", Neo4j()),
                    ]
                }
            }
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
