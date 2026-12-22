"""Standalone TuGraph projection of source-linked co-mentions. Never overwrite reference data."""
import argparse
import base64
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from qa_common import TuGraph
from auto_corpus import GRAPH, TARGET, LEXICON, clean, extract, normalize
from corpus import RAW, DIGEST, records as download_if_missing

KINDS = ("Disease", "Symptom", "Examination", "Drug")
WEIGHTS = dict(S=.15, C=.15, N=.20, R=.25, T=.15, V=.10)
PROPS = ("qa_id", "evidence", "department")
QUALITY = HERE / "auto_quality.json"


def encode(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return base64.b64encode(text.encode("utf8")).decode("ascii")


def export(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def project(records):
    tables = {label: set() for label in (*KINDS, *TARGET)}
    for ident, row in records.items():
        if not re.fullmatch(r"A\d{4}", ident) or not row["text"] or not row["relations"]:
            raise ValueError(f"Missing provenance at {ident}")
        for left, label, right in row["relations"]:
            if not left or not right or (left, "Disease") not in row["entities"] or (
                right, TARGET[label]
            ) not in row["entities"]:
                raise ValueError(f"Invalid endpoint at {ident}")
            tables["Disease"].add((left, left))
            tables[TARGET[label]].add((right, right))
            tables[label].add((left, right, ident, row["text"], row["department"]))
    if not any(tables.values()):
        raise ValueError("Refuse an empty graph")
    return tables


def read_table(db, label):
    if label in TARGET:
        q = (f"MATCH (a:Disease)-[r:{label}]->(b:{TARGET[label]}) "
             "RETURN a.id,b.id,r.qa_id,r.evidence,r.department")
    else:
        q = f"MATCH (n:{label}) RETURN n.id,n.name"
    return [tuple(row) for row in db.query(q)]


def upload(db, label, rows):
    spec = dict(label=label, format="CSV", header=0, columns=["id", "name"])
    if label in TARGET:
        spec.update(SRC_ID="Disease", DST_ID=TARGET[label], columns=["SRC_ID", "DST_ID", *PROPS])
    config = encode({"files": [spec]})
    for start in range(0, len(rows), 500):
        f = io.StringIO(newline="")
        csv.writer(f, lineterminator="\n").writerows(rows[start:start+500])
        db.query(f"CALL db.importor.dataImportor('{config}','{encode(f.getvalue())}',false,1,',')")


def count_graph(tables):
    rows = [row for rel in TARGET for row in tables[rel]]
    return dict(nodes=sum(len(tables[k]) for k in KINDS), edges=len(rows),
                records=len({r[2] for r in rows}), departments=len({r[4] for r in rows}))


def audit_retention(tables, audit):
    """Re-score reference relations actually retained after screening, grouping and import."""
    from audit_extraction import evaluate
    kept = {item["record"]: {"entities": set(), "relations": []} for item in audit["rows"]}
    for rel, target in TARGET.items():
        for left, right, source, *_ in tables[rel]:
            item = kept.get(int(source[1:]))
            if item is not None:
                item["entities"].update([(left, "Disease"), (right, target)])
                item["relations"].append((left, rel, right))
    rescored = evaluate(predictions={key: {"entities": sorted(r["entities"]), "relations": r["relations"]}
                                      for key, r in kept.items()})
    return {"records": len(kept), "retained": sorted(k for k,v in kept.items() if v["relations"]),
            "relations": rescored["metrics"]["relations"]}


def build(db, records, verify=False):
    if db.graph != GRAPH:
        raise ValueError("Only the dedicated automatic graph is supported")
    expected = project(records)
    if not verify:
        db.schema({name: "id name" for name in KINDS},
                  {r: ("Disease", t, " ".join(PROPS)) for r, t in TARGET.items()})
    labels = {row[0] for method in ("vertexLabels", "edgeLabels")
              for row in db.query(f"CALL db.{method}()")}
    if labels != set(expected):
        raise ValueError("Unexpected graph schema")
    # Preflight all labels before issuing any insert. No delete/replacement is permitted.
    previous = {label: read_table(db, label) for label in expected}
    for label, rows in previous.items():
        if len(rows) != len(set(rows)) or set(rows) - expected[label]:
            raise ValueError(f"Existing records conflict with this snapshot: {label}")
    actual = {}
    added = 0
    for label, rows in expected.items():
        pending = sorted(rows - set(previous[label]))
        if pending and not verify:
            upload(db, label, pending)
            added += len(pending)
        actual[label] = sorted(read_table(db, label))
        if sorted(rows) != actual[label]:
            raise ValueError(f"TuGraph verification failed for {label}")
    return actual, added


def calculate(tables, records, stats, audit):
    # Evaluate against the pinned *original* CSV and an external extraction reference.
    if hashlib.sha256(RAW.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected source version")
    with RAW.open(encoding="gb18030", newline="") as f:
        source = list(csv.DictReader(f))
    aliases = {}
    for kind, terms in LEXICON.items():
        for surface in terms:
            aliases.setdefault((kind, normalize(surface)), set()).add(surface)
    nodes = {(k, ident) for k in KINDS for ident, _ in tables[k]}
    valid_nodes = sum(bool(ident and ident == name and normalize(name) == name and
                           (k, name) in aliases) for k in KINDS for ident, name in tables[k])
    edges = [(label, *row) for label in TARGET for row in tables[label]]
    valid = evidence = trace = 0
    for label, a, b, key, title, dept in edges:
        valid += int(("Disease", a) in nodes and (TARGET[label], b) in nodes)
        evidence += int(all(any(alias in title for alias in aliases.get(node, ())) for node in
                            (("Disease", a), (TARGET[label], b))))
        n = int(key[1:])
        if not (1 <= n <= len(source)):
            continue
        row = source[n-1]
        trace += int(key in records and row["department"].strip() == dept and
                     clean(row["title"]) == title)
    rel = audit["metrics"]["relations"]
    ratios = dict(S=(valid, len(edges)), C=(evidence, len(edges)), N=(valid_nodes, len(nodes)),
                  R=(2 * rel["tp"], 2 * rel["tp"] + rel["fp"] + rel["fn"]),
                  T=(trace, len(edges)), V=(stats["eligible_count"], len(source)))
    if any(d <= 0 or not 0 <= n <= d for n, d in ratios.values()):
        raise ValueError("Invalid quality denominator")
    scores = {metric: n / d for metric, (n, d) in ratios.items()}
    scores["Q"] = sum(WEIGHTS[k] * scores[k] for k in WEIGHTS)
    payload = [[k, *row] for k in sorted(tables) for row in sorted(tables[k])]
    signature = hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()
    return dict(subgraph=GRAPH, source_sha256=DIGEST, graph_sha256=signature, graph=count_graph(tables),
                by_label={k: len(t) for k, t in tables.items()}, stats=stats, verified=True,
                ratios=ratios, weights=WEIGHTS, quality=scores, audit=audit["metrics"],
                retained_audit=audit_retention(tables, audit))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--verify", action="store_true", help="Only verify the existing TuGraph subgraph.")
    p.add_argument("--build-only", action="store_true", help="Skip the separate label audit.")
    args = p.parse_args()
    if not RAW.exists():
        download_if_missing()
    records, stats = extract()
    db = TuGraph(GRAPH)
    tables, added = build(db, records, args.verify)
    print(GRAPH, count_graph(tables), "inserted", added, flush=True)
    if not args.build_only:
        from audit_extraction import evaluate
        audit = evaluate()
        report = calculate(tables, records, stats, audit)
        export(HERE / "auto_audit.json", audit)
        export(QUALITY, report)
        print(report["ratios"], report["quality"])


if __name__ == "__main__":
    main()
