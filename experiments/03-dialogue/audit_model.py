"""Paired local extraction on the same title sample. Never export titles or model text."""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from corpus import RAW, DIGEST, records
from qa_common import chat

FIELDS = {"diseases": "Disease", "symptoms": "Symptom", "exams": "Examination", "drugs": "Drug"}
EDGES = {"Symptom": "MENTIONS_SYMPTOM", "Examination": "MENTIONS_EXAM", "Drug": "ASKS_ABOUT"}
PROMPT = (
    "执行标题实体抽取，不回答医疗问题。原样复制明确出现的疾病名称到 diseases，"
    "症状和不适表现到 symptoms，具体检查和检测指标到 exams，具名药品到 drugs。"
    "排除泛称、食物和药名内部的疾病词。仅抽取原文字串，不猜测。每类未提及时返回空数组。"
)
FORMAT = {"type": "object", "properties": {
    k: {"type": "array", "items": {"type": "string"}} for k in FIELDS
}, "required": list(FIELDS), "additionalProperties": False}
CACHE = RAW.parents[1] / "lab03-model-audit.jsonl"


def decode(text, output):
    fields = json.loads(output)
    if set(fields) != set(FIELDS):
        raise ValueError("missing model fields")
    entities = set()
    for key, kind in FIELDS.items():
        if not isinstance(fields[key], list):
            raise ValueError("expected a list of mentions")
        for value in fields[key]:
            if isinstance(value, str) and value and value in text:
                entities.add((value, kind))
    disease = [v for v, k in entities if k == "Disease"]
    rels = [(disease[0], EDGES[t], v) for v, t in entities if t in EDGES] if len(disease) == 1 else []
    return {"entities": sorted(entities), "relations": sorted(rels)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--resume", action="store_true", help="Reuse this protocol's completed local calls.")
    args = p.parse_args()
    if not RAW.exists():
        records()
    if hashlib.sha256(RAW.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Source version mismatch")
    with RAW.open(encoding="gb18030", newline="") as f:
        rows = list(csv.DictReader(f))
    labels = json.loads((HERE / "audit_labels.json").read_text(encoding="utf-8"))
    ids = [r["record"] for r in labels["rows"]]
    protocol = dict(model="course-qwen", temperature=0, seed=42, max_tokens=155,
                    prompt=PROMPT, schema=FORMAT, source=DIGEST)
    version = hashlib.sha256(json.dumps(protocol, sort_keys=True).encode()).hexdigest()
    outputs = {}
    if args.resume and CACHE.exists():
        for line in CACHE.read_text(encoding="utf8").splitlines():
            entry = json.loads(line)
            if entry["version"] == version and entry["record"] in ids:
                outputs[entry["record"]] = entry
    with CACHE.open("a" if args.resume else "w", encoding="utf8") as log:
        for idx, n in enumerate(ids, 1):
            if n in outputs:
                continue
            title = rows[n-1]["title"].strip()
            raw, usage = chat(PROMPT, title, max_tokens=protocol["max_tokens"], schema=FORMAT)
            try:
                pred = decode(title, raw)
                valid = True
            except (ValueError, TypeError, AttributeError):
                pred, valid = {"entities": [], "relations": []}, False
            item = dict(version=version, record=n, pred=pred, valid=valid, tokens=usage["total_tokens"])
            outputs[n] = item
            print(json.dumps(item, ensure_ascii=False), file=log, flush=True)
            if idx % 10 == 0:
                print(f"local model {idx}/{len(ids)}", flush=True)
    from audit_extraction import evaluate
    report = evaluate(predictions={k: v["pred"] for k, v in outputs.items()})
    report.update(protocol=protocol, invalid=sum(not r["valid"] for r in outputs.values()),
                  tokens=sum(r["tokens"] for r in outputs.values()))
    (HERE / "model_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print(report["metrics"])


if __name__ == "__main__":
    main()
