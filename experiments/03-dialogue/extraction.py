import json
import sys

from corpus import HERE, TEST, records, rules

sys.path.insert(0, str(HERE.parent))
from qa_common import chat


def scores(rows, predictions, field):
    def items(source):
        return {
            (k, *v)
            for k, r in source.items()
            for v in r.get(field, [])
            if isinstance(v, (list, tuple)) and all(isinstance(s, str) for s in v)
        }

    gold, predicted = items(rows), items(predictions)
    tp, fp, fn = len(gold & predicted), len(predicted - gold), len(gold - predicted)
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=tp / max(tp + fp, 1),
        recall=tp / max(tp + fn, 1),
        f1=2 * tp / max(2 * tp + fp + fn, 1),
    )


def evaluate():
    corpus = records()
    test = {f"Q{n:03}": corpus[f"Q{n:03}"] for n in TEST}
    base = {k: rules(r["text"]) for k, r in test.items()}

    def metrics(pred):
        return {f: scores(test, pred, f) for f in ("entities", "relations")}

    output = dict(test=list(test), rule=metrics(base), runs=[])

    def objects(fields):
        return {
            "type": "array",
            "items": {
                "type": "object",
                "properties": fields,
                "required": list(fields),
                "additionalProperties": False,
            },
        }

    string = {"type": "string"}
    schema = {
        "type": "object",
        "properties": {
            "entities": objects(
                {
                    "text": string,
                    "type": {
                        "type": "string",
                        "enum": ["Disease", "Symptom", "Drug", "Examination"],
                    },
                }
            ),
            "relations": objects(
                {
                    "disease": string,
                    "relation": {
                        "type": "string",
                        "enum": ["HAS_SYMPTOM", "RECOMMENDS_EXAM", "ASKS_ABOUT"],
                    },
                    "target": string,
                }
            ),
        },
        "required": ["entities", "relations"],
        "additionalProperties": False,
    }
    instruction = (
        "从这一条问答抽取原文实体及明确的关系。逐字复制实体；未提及则返回空数组。"
    )
    prompts = [
        "",
        "只用命名疾病、症状、具体药品、具体检查；询问能否吃药只表示 ASKS_ABOUT。",
        "例：高血压患者能吃党参吗？实体是高血压 Disease、党参 Drug。关系是高血压 ASKS_ABOUT 党参。",
    ]
    for i, extra in enumerate(prompts, 1):
        for temp in (0, 0.4, 0.8):
            pred = {}
            tokens = 0
            invalid = 0
            for key, record in test.items():
                raw, usage = chat(
                    instruction + extra, record["text"], temp, 400, schema
                )
                tokens += usage["total_tokens"]
                try:
                    answer = json.loads(raw)
                    pred[key] = {
                        "entities": [
                            (e["text"], e["type"]) for e in answer["entities"]
                        ],
                        "relations": [
                            (r["disease"], r["relation"], r["target"])
                            for r in answer["relations"]
                        ],
                    }
                except (ValueError, KeyError):
                    invalid += 1
                    pred[key] = {"entities": [], "relations": []}
            output["runs"].append(
                dict(
                    prompt=i,
                    temperature=temp,
                    invalid_records=invalid,
                    tokens=tokens,
                    predictions=pred,
                    **metrics(pred),
                )
            )
            print(i, temp, metrics(pred), flush=True)
    (HERE / "extraction.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    evaluate()
