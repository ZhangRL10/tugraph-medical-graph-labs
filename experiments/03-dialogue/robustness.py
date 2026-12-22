"""Paired paraphrases and a no-model control for the automatic TuGraph task."""
import argparse
from collections import Counter
import csv
import json

from auto_graph import GRAPH, HERE, QUALITY, TuGraph, build, export, extract
from auto_qa import answer
from benchmark import RESULTS, load_cases, score

PAIRS = HERE / "paraphrases.tsv"
ARCHIVE = HERE / "robustness.json"
ARMS = ("cues_only", "planned", "guided")


def pair_cases(original):
    by_id = {c["id"]: c for c in original}
    with PAIRS.open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    groups = Counter(c["id"][0] for c in rows)
    if groups != {k: 3 for k in "SEDRCMU"} or len({c["id"] for c in rows}) != 21:
        raise ValueError("Expected three distinct pairs for each of seven groups")
    if len({c["question"] for c in original + rows}) != len(original) + len(rows):
        raise ValueError("Repeated question")
    for row in rows:
        old = by_id[row["id"]]
        if any(row[k] != old[k] for k in ("intent", "key", "count")):
            raise ValueError("Pairing changed the target")
        row["expected"] = old["expected"]
    return rows


def run(db, cases, mode):
    rows = []
    for case in cases:
        out = answer(db, case["question"], mode, interactive=False)
        rows.append(dict(id=case["id"], **out))
    return rows


def correct(cases, batch):
    output = set()
    for case, row in zip(cases, batch, strict=True):
        if case["id"] != row["id"]:
            raise ValueError("Mismatched question IDs")
        if score(case, row):
            output.add(row["id"])
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rescore", action="store_true")
    args = parser.parse_args()
    records, _ = extract()
    original = load_cases(records)
    variants = pair_cases(original)
    base = json.loads(RESULTS.read_text(encoding="utf8"))
    graph = json.loads(QUALITY.read_text(encoding="utf8"))["graph_sha256"]
    if base["cases"] != original or base["protocol"]["graph_sha256"] != graph:
        raise ValueError("First regenerate the matching baseline")
    if args.rescore:
        saved = json.loads(ARCHIVE.read_text(encoding="utf8"))
        control, runs = saved["original_cues_only"], saved["runs"]
    else:
        db = TuGraph(GRAPH)
        build(db, records, verify=True)
        control = run(db, original, "cues_only")
        runs = {mode: run(db, variants, mode) for mode in ARMS}
    paired = {q["id"] for q in variants}
    summary = {}
    for mode in ARMS:
        baseline = control if mode == "cues_only" else base["runs"][mode]
        all_hits = correct(original, baseline)
        before = all_hits & paired
        after = correct(variants, runs[mode])
        summary[mode] = dict(original_48=len(all_hits), paired_21=len(before),
                             paraphrased_21=len(after), lost=sorted(before-after),
                             gained=sorted(after-before))
    out = dict(protocol=base["protocol"], summary=summary, cases=variants,
               original_cues_only=control, runs=runs)
    if args.rescore:
        if out != saved:
            raise ValueError("Paired results changed")
    else:
        export(ARCHIVE, out)
    print(summary)


if __name__ == "__main__":
    main()
