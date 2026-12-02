"""Import SIDER PT pairs into the dedicated TuGraph pilot and read the graph back."""

import base64
import csv
import getpass
import gzip
import io
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from prepare_sider import DATA, fetch_inputs

HERE = Path(__file__).resolve().parent
GRAPH = "sider_lab02_pilot"
DESCRIPTION = "SIDER 4.1 full PT graph for experiment 02 pilot"
SCHEMA = HERE.parent / "01-tugraph" / "import.json"
QUERIES = {
    "Drug": "MATCH (d:Drug) RETURN d.id, d.name",
    "Reaction": "MATCH (r:Reaction) RETURN r.id, r.name",
    "LISTS": "MATCH (d:Drug)-[:LISTS]->(r:Reaction) RETURN d.id, r.id",
}


def source_graph():
    fetch_inputs()
    with (DATA / "drug_names.tsv").open(encoding="utf-8", newline="") as f:
        names = dict(csv.reader(f, delimiter="\t"))
    reactions, edges = {}, set()
    with gzip.open(DATA / "meddra_all_se.tsv.gz", "rt", encoding="utf-8", newline="") as f:
        for drug, _, _, level, concept, name in csv.reader(f, delimiter="\t"):
            if level == "PT" and drug and concept:
                if reactions.setdefault(concept, name) != name:
                    raise ValueError(f"Conflicting PT names for {concept}")
                edges.add((drug, concept))
    return {"Drug": {(drug, names[drug]) for drug, _ in edges},
            "Reaction": set(reactions.items()), "LISTS": edges}


def post(path, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request("http://127.0.0.1:7070" + path, json.dumps(body).encode(), headers)
    try:
        with urlopen(request, timeout=120) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(exc.read().decode()) from exc


def connect():
    password = os.environ.get("TUGRAPH_PASSWORD") or getpass.getpass("TuGraph password: ")
    token = post("/login", {"user": os.getenv("TUGRAPH_USER", "admin"), "password": password})["jwt"]

    def query(script, graph=GRAPH):
        return post("/cypher", {"graph": graph, "script": script}, token)["result"]

    return query


def encode(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def import_verified(query):
    expected = source_graph()
    graphs = dict(query("CALL dbms.graph.listGraphs()", graph="default"))
    if GRAPH not in graphs:
        query(f"CALL dbms.graph.createGraph('{GRAPH}', '{DESCRIPTION}', 1)", graph="default")
    elif json.loads(graphs[GRAPH])["description"] != DESCRIPTION:
        raise ValueError(f"Graph already exists with a different description: {GRAPH}")
    config = json.loads(SCHEMA.read_text(encoding="utf-8"))
    labels = {row[0] for proc in ("vertexLabels", "edgeLabels") for row in query(f"CALL db.{proc}()")}
    missing = [spec for spec in config["schema"] if spec["label"] not in labels]
    if missing:
        query("CALL db.importor.schemaImportor('%s')" % encode(json.dumps({"schema": missing})))

    verified = {}
    for spec in config["files"]:
        label = spec["label"]
        before = list(map(tuple, query(QUERIES[label])))
        existing = set(before)
        if len(existing) != len(before) or existing - expected[label]:
            raise ValueError(f"Unexpected records in {GRAPH}/{label}")
        pending = sorted(expected[label] - existing)
        description = encode(json.dumps({"files": [spec]}))
        for start in range(0, len(pending), 5000):
            content = io.StringIO(newline="")
            csv.writer(content, lineterminator="\n").writerows(pending[start:start + 5000])
            query(f"CALL db.importor.dataImportor('{description}', '{encode(content.getvalue())}', false, 1, ',')")
        actual = sorted(map(tuple, query(QUERIES[label])))
        if actual != sorted(expected[label]):
            raise ValueError(f"TuGraph read-back differs from SIDER: {label}")
        verified[label] = actual
        print(f"{GRAPH}: verified {len(actual):,} {label} records", flush=True)
    return verified
