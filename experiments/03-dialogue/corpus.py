"""Reviewed source spans. Row numbers are one-based CSV records after the header."""

import csv
import hashlib
import re
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
RAW = HERE.parents[1] / "data/raw/chinese-dialogue/internal.csv"
URL = (
    "https://raw.githubusercontent.com/Toyhom/Chinese-medical-dialogue-data/"
    "26724a4357fcd142f0cab81188cacf1a2dd8a827/" + quote("样例_内科5000-6000.csv")
)
DIGEST = "133e5f7e9a3255468375c258381d131b1dc0a4fff6d431cbe743884139b1eb25"
NORMAL = {
    "喝水多": "多饮",
    "小便多": "多尿",
    "饭量大": "多食",
    "高血压病": "高血压",
    "测定血压": "血压测定",
    "心率慢": "心率慢",
}
TARGET = {
    "HAS_SYMPTOM": "Symptom",
    "RECOMMENDS_EXAM": "Examination",
    "ASKS_ABOUT": "Drug",
}
# Only explicitly described symptoms, examinations and drug questions are in scope.
ANNOTATIONS = {
    1: ("title", "", "", "高血压/Disease 党参/Drug", "ASKS_ABOUT"),
    4: ("title", "", "", "糖尿病/Disease", ""),
    7: (
        "answer",
        "如喝水多",
        "体重减轻",
        "糖尿病/Disease 喝水多/Symptom 小便多/Symptom 饭量大/Symptom 体重减轻/Symptom",
        "HAS_SYMPTOM",
    ),
    9: ("title", "", "", "胃反流/Disease", ""),
    12: (
        "answer",
        "平时要",
        "测定血压",
        "高血压/Disease 测定血压/Examination",
        "RECOMMENDS_EXAM",
    ),
    13: (
        "answer",
        "高血压病的确诊",
        "血压测定",
        "高血压病/Disease 血压测定/Examination",
        "RECOMMENDS_EXAM",
    ),
    14: ("title", "", "", "癫痫/Disease", ""),
    15: (
        "answer",
        "高血压再次",
        "的症状",
        "高血压/Disease 头晕/Symptom 脸红/Symptom",
        "HAS_SYMPTOM",
    ),
    16: ("title", "", "", "高血压/Disease 乌鸡白凤丸/Drug", "ASKS_ABOUT"),
    28: ("title", "", "", "原发性高血压/Disease", ""),
    39: ("title", "", "", "高血压/Disease 丹参片/Drug", "ASKS_ABOUT"),
}
TEST = (4, 7, 13, 15, 28, 39)
LEXICON = {
    "Disease": ["高血压病", "高血压", "糖尿病", "癫痫", "胃反流"],
    "Symptom": ["头晕", "小便多", "体重减轻"],
    "Drug": ["党参", "乌鸡白凤丸"],
    "Examination": ["测定血压", "血压测定"],
}


def records():
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(URL, timeout=90) as res:
            data = res.read()
        if hashlib.sha256(data).hexdigest() != DIGEST:
            raise ValueError("CSV checksum mismatch")
        RAW.write_bytes(data)
    if hashlib.sha256(RAW.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("CSV checksum mismatch")
    with RAW.open(encoding="gb18030", newline="") as source:
        rows = list(csv.DictReader(source))
    result = {}
    for n, (field, start, end, labels, kind) in ANNOTATIONS.items():
        row = rows[n - 1]
        text = row[field].strip()
        if start:
            text = text[
                text.index(start) : text.index(end, text.index(start)) + len(end)
            ]
            if n in (7, 12):
                text = row["title"].strip() + " " + text
        text = re.sub(r"\s+", " ", text)
        entities = [tuple(e.split("/")) for e in labels.split()]
        if not all(word in text for word, _ in entities):
            raise ValueError(f"Annotation does not match row {n}")
        relations = [
            (entities[0][0], kind, word)
            for word, t in entities[1:]
            if kind and t == TARGET[kind]
        ]
        result[f"Q{n:03}"] = dict(text=text, entities=entities, relations=relations)
    return result


def rules(text):
    mentions = []
    for kind, words in LEXICON.items():
        for m in re.finditer(
            "|".join(map(re.escape, sorted(words, key=len, reverse=True))), text
        ):
            mentions.append((m[0], kind))
    relations = []
    for d, t in mentions:
        if t != "Disease":
            continue
        for rel, dst in TARGET.items():
            cue = {
                "HAS_SYMPTOM": "症状|出现",
                "ASKS_ABOUT": "吃",
                "RECOMMENDS_EXAM": "测定|确诊",
            }[rel]
            if re.search(cue, text):
                relations.extend((d, rel, w) for w, k in mentions if k == dst)
    return dict(entities=mentions, relations=relations)
