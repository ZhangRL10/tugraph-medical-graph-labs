"""Offline, record-level audit of headline extraction. Never publishes source titles."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE.parents[1] / "data/raw/chinese-dialogue/internal.csv"
LABELS = HERE / "audit_labels.json"
# UTF-8, LF and no surrounding whitespace. Recorded before running the extractor.
LABEL_DIGEST = "f60c86a19151aac1ab3cb7da1bf904db7e2861b974f320dc34a523d0c00842e9"
EXCLUDED = {1, 4, 7, 9, 12, 13, 14, 15, 16, 28, 39}
TARGET = {
    "MENTIONS_SYMPTOM": "Symptom",
    "MENTIONS_EXAM": "Examination",
    "ASKS_ABOUT": "Drug",
}
TYPES = {"entities": ("Disease", *TARGET.values()), "relations": tuple(TARGET)}


def _load():
    text = LABELS.read_text(encoding="utf-8").strip()
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != LABEL_DIGEST:
        raise ValueError("The frozen reference labels have changed")
    data = json.loads(text)
    if not RAW.is_file():
        raise FileNotFoundError("Prepare the original medical dialogue CSV before auditing")
    if hashlib.sha256(RAW.read_bytes()).hexdigest() != data["sha256"]:
        raise ValueError("The audit requires the exact CSV revision used for labeling")
    with RAW.open(encoding="gb18030", newline="") as file:
        titles = {i: r[data["field"]].strip() for i, r in enumerate(csv.DictReader(file), 1)}

    rows = data["rows"]
    ids = {r["record"] for r in rows}
    selected = {titles[i] for i in ids}
    if len(ids) != len(rows) or len(selected) != len(rows):
        raise ValueError("Duplicate reference record or title")
    if ids & EXCLUDED or selected & {titles[i] for i in EXCLUDED}:
        raise ValueError("Audit set overlaps the original 11 samples")
    for row in rows:
        i = row["record"]
        entities = {tuple(e) for e in row["entities"]}
        diseases = {word for word, kind in entities if kind == "Disease"}
        for word, kind in entities:
            if not word or word not in titles[i] or kind not in TYPES["entities"]:
                raise ValueError(f"Invalid entity label in record {i}")
        for src, relation, dst in row["relations"]:
            if diseases != {src} or (dst, TARGET[relation]) not in entities:
                raise ValueError(f"Invalid relation label in record {i}")
    return rows, titles, data["sha256"]


def _canonical(items, normalize):
    """Keep types and directions; apply the same alias map to both sides."""
    return {
        "entities": {(normalize(name), kind) for name, kind in items["entities"]},
        "relations": {
            (normalize(src), kind, normalize(dst)) for src, kind, dst in items["relations"]
        },
    }


def _metrics(counts):
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / max(1, tp + fp),
        "recall": tp / max(1, tp + fn),
        "f1": 2 * tp / max(1, 2 * tp + fp + fn),
    }


def _score(rows, prediction_at, normalize):
    # Sum per-record intersections, not global sets. Repeated facts in different
    # titles must each be recovered from their own source to get credit.
    totals = {field: Counter() for field in TYPES}
    by_type = {field: {kind: Counter() for kind in kinds} for field, kinds in TYPES.items()}
    details = []
    exact = Counter()
    negative_fp = positive_empty = positives = 0
    for row in rows:
        i = row["record"]
        gold = _canonical(row, normalize)
        predicted = _canonical(prediction_at(i), normalize)
        detail = {"record": i, "group": row["group"]}
        for field in TYPES:
            g, p = gold[field], predicted[field]
            exact[field] += g == p
            parts = {"tp": g & p, "fp": p - g, "fn": g - p}
            detail[field] = {}
            for label, items in parts.items():
                detail[field][label] = [list(item) for item in sorted(items)]
                totals[field][label] += len(items)
                for item in items:
                    by_type[field].setdefault(item[1], Counter())[label] += 1
        exact["joint"] += gold == predicted
        positives += bool(gold["relations"])
        if not gold["relations"] and predicted["relations"]:
            negative_fp += 1
        if gold["relations"] and not predicted["relations"]:
            positive_empty += 1
        details.append(detail)
    return {
        "summary": {
            "n": len(rows),
            "groups": dict(Counter(r["group"] for r in rows)),
            "positive": positives,
            "negative": len(rows) - positives,
            "negative_with_relation": negative_fp,
            "positive_without_relation": positive_empty,
            "exact_records": dict(exact),
            "raw_reference_counts": {
                field: sum(len(r[field]) for r in rows) for field in TYPES
            },
        },
        "metrics": {field: _metrics(counts) for field, counts in totals.items()},
        "by_type": {
            field: {kind: _metrics(counts) for kind, counts in groups.items()}
            for field, groups in by_type.items()
        },
        "rows": details,
    }


def evaluate(predictions=None):
    """Score the local rules or an external mapping keyed by integer CSV record.

    Each value contains entity pairs and directed relation triples. Supply empty
    lists for an explicit abstention. Never drop a missing record from the score.
    """
    rows, titles, source_hash = _load()
    import auto_corpus

    if predictions is not None:
        missing = {r["record"] for r in rows} - predictions.keys()
        if missing:
            raise ValueError(f"Missing predictions for CSV record IDs: {sorted(missing)}")
        prediction_at = predictions.__getitem__
    else:
        def prediction_at(i):
            return auto_corpus.predict(titles[i])

    report = _score(rows, prediction_at, auto_corpus.normalize)
    report["summary"]["source_rows"] = len(titles)
    report["source_sha256"] = source_hash
    report["label_sha256"] = LABEL_DIGEST
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
