"""Repeatable, paired Text2Cypher trials against a frozen projection. No patient text in outputs."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from time import perf_counter

from auto_corpus import extract
from auto_graph import GRAPH, HERE, QUALITY, TuGraph, build, export
from auto_qa import MODES, answer, COUNT, execute, template, terms, RELATIONS

CASES = HERE / "query_cases.tsv"
RESULTS = HERE / "auto_results.json"
SOURCE = {"symptoms": "MENTIONS_SYMPTOM", "exams": "MENTIONS_EXAM", "drugs": "ASKS_ABOUT"}


def reference(case, records):
    """Independent projection joins on extracted tuples. No Cypher or model for the answer key."""
    key, kind = case["key"], case["intent"]
    facts = [(d, r, term, source) for source, row in records.items() for d, r, term in row["relations"]]
    if kind == "unsupported":
        return []
    if kind in SOURCE:
        out = {(term, source) for d, r, term, source in facts if d == key and r == SOURCE[kind]}
    elif kind in ("reverse", "via"):
        diseases = {(d, source) for d, r, term, source in facts if r == "MENTIONS_SYMPTOM" and term == key}
        if kind == "reverse":
            out = diseases
        else:
            out = {(term, source, previous) for disease, previous in diseases
                   for d, r, term, source in facts if d == disease and r == "MENTIONS_EXAM"}
    else:
        raise ValueError("Invalid test intent")
    if not out:
        raise ValueError(f"Expected a nonempty reference: {case['id']}")
    if case["count"] == "1":
        return [[len({row[0] for row in out})]]
    if len(out) > 100:
        raise ValueError("Gold answer exceeds the read limit")
    return [list(row) for row in sorted(out)]


def load_cases(records):
    with CASES.open(encoding="utf8", newline="") as f:
        cases = [{**row, "expected": reference(row, records)} for row in csv.DictReader(f, delimiter="\t")]
    if len({q["id"] for q in cases}) != 48 or len({q["question"] for q in cases}) != len(cases):
        raise ValueError("Expected 48 different questions")
    return cases


def score(case, result):
    if case["intent"] == "unsupported":
        return result["status"] == "abstain" and not result["rows"]
    if result["status"] != "executed":
        return False
    if case["count"] == "1":
        return result["rows"] == case["expected"]
    return set(map(tuple, result["rows"])) == set(map(tuple, case["expected"]))


def no_hint(db, question, planned):
    """Replay the same model selection without the explicit wording correction."""
    if not planned.get("corrected"):
        return {k: planned[k] for k in ("query", "rows", "status")}
    name, kind = next(iter(terms(question)))
    intent = planned["model_intent"]
    allowed = RELATIONS if kind == "Disease" else ("via", "reverse")
    query = template(name, intent, bool(COUNT.search(question))) if intent in allowed else "NO_EVIDENCE"
    return execute(db, query)


def summarize(cases, runs):
    groups = sorted({q["id"][0] for q in cases})
    counts, correct, breakdown = {}, {}, {}
    for mode, batch in runs.items():
        if len(batch) != len(cases):
            raise ValueError("Missing questions")
        for question, row in zip(cases, batch, strict=True):
            if question["id"] != row["id"]:
                raise ValueError("Misaligned test ID")
            row["correct"] = score(question, row)
        correct[mode] = sum(row["correct"] for row in batch)
        counts[mode] = dict(Counter(r["status"] for r in batch))
        breakdown[mode] = {g: sum(r["correct"] for r in batch if r["id"].startswith(g)) for g in groups}
    return dict(total=len(cases), correct=correct, statuses=counts, by_group=breakdown,
                corrected=sum(bool(r.get("corrected")) for r in runs["planned"]),
                model_calls=sum(bool(r.get("usage")) for mode in MODES for r in runs[mode]),
                tokens=sum(r.get("usage", {}).get("total_tokens", 0) for mode in MODES for r in runs[mode]))


def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rescore", action="store_true", help="Check archived responses without live services.")
    p.add_argument("--add-guided", action="store_true", help="Append a follow-up to a frozen four-mode run.")
    p.add_argument("--check", action="store_true", help="Verify question definitions without inference.")
    args = p.parse_args()
    records, _ = extract()
    cases = load_cases(records)
    quality = json.loads(QUALITY.read_text(encoding="utf8"))
    meta = dict(graph=GRAPH, graph_sha256=quality["graph_sha256"],
                cases_sha256=hashlib.sha256(CASES.read_text(encoding="utf8").strip().encode()).hexdigest())
    if args.check:
        print(len(cases), "checks", max(len(q["expected"]) for q in cases), "max rows")
        return
    if args.rescore:
        stored = json.loads(RESULTS.read_text(encoding="utf8"))
        if stored["protocol"] != meta or stored["cases"] != cases:
            raise ValueError("Graph or test protocol changed")
        runs = stored["runs"]
    else:
        db = TuGraph(GRAPH)
        build(db, records, verify=True)
        runs = {mode: [] for mode in (*MODES, "intent_only")}
        if args.add_guided:
            stored = json.loads(RESULTS.read_text(encoding="utf8"))
            if stored["protocol"] != meta or stored["cases"] != cases or "guided" in stored["runs"]:
                raise ValueError("Need the matching four-mode archive without guided trials")
            runs.update(stored["runs"])
        for mode in MODES:
            if runs[mode]:
                continue
            for i, q in enumerate(cases, start=1):
                t0 = perf_counter()
                response = answer(db, q["question"], mode, interactive=False)
                result = dict(id=q["id"], ms=round((perf_counter()-t0)*1000), **response)
                result["rows"] = sorted(result["rows"])
                runs[mode].append(result)
                if mode == "planned":
                    replay = no_hint(db, q["question"], response)
                    replay["rows"] = sorted(replay["rows"])
                    runs["intent_only"].append(dict(id=q["id"], **replay))
                if i % 12 == 0:
                    print(mode, i, "/", len(cases), flush=True)
    summary = summarize(cases, runs)
    if args.rescore:
        if summary != stored["summary"]:
            raise ValueError("Summary does not match archived results")
    else:
        export(RESULTS, dict(protocol=meta, summary=summary, cases=cases, runs=runs))
    print(summary)


if __name__ == "__main__":
    run()
