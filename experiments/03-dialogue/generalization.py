"""Compare three controllers against the same graph, output constraints and paired goals."""
import argparse
import csv
import hashlib
import json
from collections import Counter

from adaptive import adaptive_answer
from auto_graph import GRAPH, HERE, QUALITY, TuGraph, build, export, extract
from auto_qa import answer
from benchmark import CASES, RESULTS, load_cases, score

HELDOUT = HERE / "heldout.tsv"
REPORT = HERE / "generalization.json"
MODES = ("cues_only", "planned", "semantic", "adaptive")


def fingerprint(path):
    return hashlib.sha256(path.read_text(encoding="utf8").strip().encode()).hexdigest()


def variants(original):
    with HELDOUT.open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    with (HERE / "paraphrases.tsv").open(encoding="utf8", newline="") as f:
        previous = list(csv.DictReader(f, delimiter="\t"))
    seen = {row["question"] for row in original + previous}
    for c, new in zip(original, rows, strict=True):
        if any(c[k] != new[k] for k in ("id", "intent", "key", "count")):
            raise ValueError("Original goal changed: " + c["id"])
        if not new["question"].strip() or new["question"] in seen:
            raise ValueError("Empty or repeated question")
        if c["key"] != "-" and c["key"] not in new["question"]:
            raise ValueError("Missing anchor: " + c["id"])
        seen.add(new["question"])
        new["expected"] = c["expected"]
    return rows


def collect(db, cases, mode):
    batch = []
    for c in cases:
        # The controller only receives the user text, never the label or source answers.
        if mode == "adaptive":
            output = adaptive_answer(db, c["question"], interactive=False)
        else:
            output = answer(db, c["question"], mode, interactive=False)
        output["rows"] = sorted(output["rows"])
        batch.append({"id": c["id"], **output})
    return batch


def evaluate(cases, runs):
    summary = dict(original=len(cases["original"]), challenge=len(cases["challenge"]),
                   methods={k: {} for k in MODES}, calls={k: {} for k in MODES})
    details = {}
    for name, questions in cases.items():
        details[name] = {}
        for mode in MODES:
            results = runs[name][mode]
            hits, called, states, missed = Counter(), [], Counter(), []
            for question, row in zip(questions, results, strict=True):
                key = question["id"]
                if key != row["id"]:
                    raise ValueError("Misaligned IDs")
                states[row["status"]] += 1
                if row.get("usage"):
                    called.append(key)
                if score(question, row):
                    hits[key[0]] += 1
                else:
                    missed.append(key)
            if mode == "cues_only" and called:
                raise ValueError("Control unexpectedly used the model")
            summary["methods"][mode][name] = sum(hits.values())
            summary["calls"][mode][name] = len(called)
            details[name][mode] = dict(correct_by_group=dict(hits), failed=missed,
                                       statuses=dict(states), model_calls=len(called))
        base = set(details[name]["cues_only"]["failed"])
        for mode in ("semantic", "planned", "adaptive"):
            new = set(details[name][mode]["failed"])
            details[name][mode + "_vs_rules"] = dict(gains=sorted(base-new), losses=sorted(new-base))
    return summary, details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rescore", action="store_true", help="Check archived predictions offline.")
    args = parser.parse_args()
    records, _ = extract()
    original = load_cases(records)
    cases = {"original": original, "challenge": variants(original)}
    base = json.loads(RESULTS.read_text(encoding="utf8"))
    graph = json.loads(QUALITY.read_text(encoding="utf8"))["graph_sha256"]
    protocol = dict(graph=GRAPH, graph_sha256=graph, cases_sha256=fingerprint(CASES))
    if base["protocol"] != protocol or base["cases"] != original:
        raise ValueError("Rebuild the matching benchmark first")
    files = [HELDOUT, HERE / "semantic.py", HERE / "auto_qa.py", HERE / "adaptive.py"]
    versions = {file.name: fingerprint(file) for file in files}
    if args.rescore:
        saved = json.loads(REPORT.read_text(encoding="utf8"))
        runs = saved["runs"]
    else:
        db = TuGraph(GRAPH)
        build(db, records, verify=True)
        runs = {name: {} for name in cases}
        for name, questions in cases.items():
            for mode in MODES:
                runs[name][mode] = collect(db, questions, mode)
                print(name, mode, "complete", flush=True)
    summary, details = evaluate(cases, runs)
    output = dict(baseline=protocol, versions=versions, summary=summary, details=details, runs=runs)
    if args.rescore:
        if saved != output:
            raise ValueError("Task, implementation or scoring changed")
    else:
        export(REPORT, output)
    print(summary)
    print({k: v["semantic_vs_rules"] for k, v in details.items()})


if __name__ == "__main__":
    main()
