"""Build the SIDER teaching graph and check the assignment against its source rows."""

import argparse
import base64
import csv
import getpass
import gzip
import io
import json
import os
import uuid
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
RAW = HERE.parents[1] / "data/raw/sider-4.1"
GRAPH = "sider_lab01"
DESCRIPTION = "SIDER 4.1 teaching sample for experiment 01"
DRUG_IDS = {"CID100001301", "CID100001983", "CID100002244",
            "CID100003672", "CID100004091", "CID100004594"}
READ_BACK = {
    "Drug": "MATCH (d:Drug) RETURN d.id, d.name",
    "Reaction": "MATCH (r:Reaction) RETURN r.id, r.name",
    "LISTS": "MATCH (d:Drug)-[:LISTS]->(r:Reaction) RETURN d.id, r.id",
}
RANKING = """MATCH (d:Drug)-[:LISTS]->(r:Reaction)
RETURN d.name AS drug, count(DISTINCT r.id) AS reactions
ORDER BY reactions DESC, drug ASC LIMIT 5"""


def csv_text(rows):
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\n").writerows(sorted(rows))
    return out.getvalue()


def prepare(config):
    with (RAW / "drug_names.tsv").open(encoding="utf-8", newline="") as source:
        names = dict(csv.reader(source, delimiter="\t"))
    drugs = {(drug, names[drug]) for drug in DRUG_IDS}
    labels = {}
    links = set()
    with gzip.open(RAW / "meddra_all_se.tsv.gz", "rt", encoding="utf-8", newline="") as source:
        for drug, _, _, term_type, concept, name in csv.reader(source, delimiter="\t"):
            if drug in DRUG_IDS and term_type == "PT" and concept:
                if labels.setdefault(concept, name) != name:
                    raise ValueError(f"Inconsistent preferred name for {concept}")
                links.add((drug, concept))
    tables = {"Drug": drugs, "Reaction": set(labels.items()), "LISTS": links}
    for spec in config["files"]:
        path = HERE / spec["path"]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(csv_text(tables[spec["label"]]).encode())
    return tables


def post(path, payload, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request("http://127.0.0.1:7070" + path, json.dumps(payload).encode(), headers)
    try:
        with urlopen(req, timeout=45) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(error.read().decode()) from error


def encoded(value):
    return base64.b64encode(value.encode()).decode()


def run(config, tables, *, import_only=False):
    password = os.environ.get("TUGRAPH_PASSWORD") or getpass.getpass("TuGraph password: ")
    token = post("/login", {"user": os.environ.get("TUGRAPH_USER", "admin"), "password": password})["jwt"]
    evidence = []

    def query(script, *, graph=GRAPH, step=None):
        reply = post("/cypher", {"graph": graph, "script": script}, token)
        rows = reply["result"]
        if step:
            evidence.append({"step": step, "query": script,
                             "columns": [c["name"] for c in reply["header"]], "rows": rows})
            print(f"\n[{step}]\n{script}\n{rows}")
        return rows

    graphs = dict(query("CALL dbms.graph.listGraphs()", graph="default"))
    if GRAPH not in graphs:
        query(f"CALL dbms.graph.createGraph('{GRAPH}', '{DESCRIPTION}', 1)", graph="default")
    elif json.loads(graphs[GRAPH])["description"] != DESCRIPTION:
        raise ValueError(f"Graph name is already in use: {GRAPH}")

    labels = {row[0] for proc in ["vertexLabels", "edgeLabels"]
              for row in query(f"CALL db.{proc}()")}
    missing = [s for s in config["schema"] if s["label"] not in labels]
    if missing:
        schema = encoded(json.dumps({"schema": missing}))
        query(f"CALL db.importor.schemaImportor('{schema}')")
    query("CALL db.vertexLabels()", step="Vertex labels")
    query("CALL db.edgeLabels()", step="Edge labels")

    for spec in config["files"]:
        label = spec["label"]
        expected = tables[label]
        current = [tuple(row) for row in query(READ_BACK[label])]
        if len(current) != len(set(current)) or set(current) - expected:
            raise ValueError(f"Unexpected or duplicate {label} records in {GRAPH}")
        missing_rows = expected.difference(current)
        if missing_rows:
            description = encoded(json.dumps({"files": [spec]}))
            content = encoded(csv_text(missing_rows))
            query(f"CALL db.importor.dataImportor('{description}', '{content}', false, 1, ',')")
        if sorted(query(READ_BACK[label])) != sorted(map(list, expected)):
            raise ValueError(f"Import verification failed: {label}")
    query("MATCH (d:Drug) RETURN count(d) AS drugs", step="Imported drugs")
    query("MATCH (r:Reaction) RETURN count(r) AS reactions", step="Imported reactions")
    query("MATCH ()-[e:LISTS]->() RETURN count(e) AS links", step="Imported links")

    if import_only:
        return {label: len(rows) for label, rows in tables.items()}

    test_id = "DEMO_" + uuid.uuid4().hex[:12]
    demo = f"(d:Drug {{id:'{test_id}'}})"
    reaction = "(r:Reaction {id:'C0027497'})"  # Nausea
    read = f"MATCH {demo}-[:LISTS]->(r:Reaction) RETURN d.name AS drug, r.name AS reaction"
    try:
        query(f"MATCH {reaction} CREATE (d:Drug {{id:'{test_id}',name:'demo_v1'}})-[:LISTS]->(r)"
              " RETURN d.name AS drug, r.name AS reaction", step="Create")
        if query(read, step="Read") != [["demo_v1", "Nausea"]]:
            raise ValueError("Create/read verification failed")
        query(f"MATCH {demo} SET d.name='demo_v2' RETURN d.name AS updated", step="Update")
        if query(read, step="Read after update") != [["demo_v2", "Nausea"]]:
            raise ValueError("Update verification failed")
    finally:
        query(f"MATCH {demo}-[e:LISTS]->() DELETE e", step="Delete edge")
        query(f"MATCH {demo} DELETE d", step="Delete vertex")
    if query(f"MATCH {demo} RETURN count(d) AS remaining", step="Check deletion") != [[0]]:
        raise ValueError("Delete verification failed")

    counts = Counter(drug for drug, _ in tables["LISTS"])
    expected_top = sorted(([name, counts[drug]] for drug, name in tables["Drug"]),
                          key=lambda row: (-row[1], row[0]))[:5]
    if query(RANKING, step="Top five") != expected_top:
        raise ValueError("Database ranking differs from the SIDER source")
    output = HERE / "results.json"
    output.with_suffix(".tmp").write_text(json.dumps({"graph": GRAPH, "steps": evidence},
                                                      indent=2) + "\n", encoding="utf-8")
    output.with_suffix(".tmp").replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-only", action="store_true", help="Only generate the three CSV files")
    args = parser.parse_args()
    config = json.loads((HERE / "import.json").read_text(encoding="utf-8"))
    tables = prepare(config)
    print({label: len(rows) for label, rows in tables.items()})
    if not args.prepare_only:
        run(config, tables)
