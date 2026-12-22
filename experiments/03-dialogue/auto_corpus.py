"""用规则提取问答标题中的词项共现。只读本地 CSV，不联网、不访问标注或数据库。

问答标题不是诊断依据。MENTIONS_EXAM 包含被提及的检查项目和指标，
ASKS_ABOUT 只表示同一标题询问药品，不表示用药推荐。
"""

import csv
import hashlib
import io
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from auto_lexicon import LEXICON, NORMAL, TARGET, TYPES

GRAPH = "dialogue_auto_lab03"
RAW = Path(__file__).resolve().parents[2] / "data/raw/chinese-dialogue/internal.csv"
SHA256 = "133e5f7e9a3255468375c258381d131b1dc0a4fff6d431cbe743884139b1eb25"
MAX_LENGTH = 23
MAX_PER_STRATUM = 25
RELATION = {dst: rel for rel, dst in TARGET.items()}

# 仅接受由已知术语、普通问句成分及标点完整组成的短标题。
# 未识别的姓名、少见词串、地点、联系方式和数字均不通过，不做截断或替换。
CONTEXT = """
    我 本人 请问 求问 咨询 想咨询 想知道 患者 病人 病患 患儿 小儿 儿童
    了 得了 患有 患 患上 得 引起 引发 导致 会 出现 发生 发作 发病
    发作时 发病时 是 是不是 是否 因为 因 成为 造成 有 有关 关系 之间
    与 和 或 以及 并 伴 伴有 还 还有 又 而且 但是 但 没 没有 只有 无
    的 地 这 这种 那 就 就是 在 于 被 让 人 也 都 该 需 需要 要 能
    能否 可以 能不能 可不可以 不能 可 必须 应该 应当 有必要 不 会不会
    怎么办 怎么样 怎么 怎么回事 如何 怎样 为何 为什么 是什么 什么
    哪些 哪种 哪个 咋办 咋样 咋 吗 呢 么 吧 啊 行 好 好吗 多少 几
    多久 什么时候 有什么 有用 有效 有害 有影响 有危害 危害 影响 原因
    问题 情况 表现 常见 症状 病因 严重 危险 最 更 很 太 比较 有点
    现在 最近 之前 后 前 时 以后 过 曾经 经常 总是 老是 间歇性 长期
    突然 天天 反复 一直 多次 反反复复 今天 昨天 又 先 已经 刚 仍
    如何处理 治疗 处理 治 医治 救治 治好 治愈 缓解 解决 改善 康复
    预防 消除 减轻 调节 控制 稳定 降低 增加 升高 降下来 检查 检测
    做 查 查出 看出 出来 显示 诊断 诊断为 确定 确诊 怀疑 体检 验血
    结果 指标 指数 数值 标准 算 多少 正常 异常 阳性 阴性 高 低 偏高
    过高 偏低 准确 准 值 达到 大 小 多 少 点 变 变成 感染 传染
    打 吃 服 服用 口服 用 使用 注射 服药 用药 吃药 喝 停 停药
    药 药物 中药 西药 药品 副作用 作用 缓释片 片 肠溶片 粉 汤 胶囊
    大三阳 小三阳 病毒 肝部 肝 胃 肠胃 慢性 急性 型 早期 晚期 初期
    轻度 中度 重度 性 发 热 浑身 肌肉 四肢 全身 脚 脚部 肚子
    难受 不舒服 有痰 白痰 无痰 痰 想 吐 鼻涕 痛 疼 出 反复
""".split()

# 不将药品、疫苗或抗体名称中的疾病字样拆作独立病名。
IGNORE = {
    "感冒药", "感冒颗粒", "感冒胶囊", "高血压药", "糖尿病药",
    "乙肝疫苗", "乙型肝炎疫苗", "甲肝疫苗", "流感疫苗", "乙肝抗体",
    "丙肝抗体", "乙肝病毒携带者", "乙肝病毒表面抗体", "乙肝病毒核心抗体",
}
ASKS = re.compile(r"[?吗么呢]|是否|如何|怎样|咋|为何|哪|能否|能不能|可否|可不可以|会不会|要不要|行不行|有无")
PUNCTUATION = "。？！、，,.?!:;；："


def pattern(words):
    return re.compile("|".join(re.escape(w) for w in sorted(words, key=lambda w: (-len(w), w))))


MENTION = pattern(set(NORMAL) | IGNORE)
SAFE_WORD = pattern(set(CONTEXT) | set(PUNCTUATION))


def clean(text):
    return unicodedata.normalize("NFKC", re.sub(r"\s+", "", text)).upper()


def normalize(word):
    """已知别名返回规范名，未知词保留清理后的原值。"""
    word = clean(word)
    return NORMAL.get(word, word)


def _allowed(text):
    # 仅在医学术语以外的剩余片段中匹配普通问句成分，避免未知词跨边界拼接。
    for part in MENTION.split(text):
        pos = 0
        while pos < len(part):
            match = SAFE_WORD.match(part, pos)
            if not match:
                return False
            pos = match.end()
    return True


def predict(title):
    """按从左到右、最长匹配优先提取，多个不同病名时不猜测对应关系。"""
    text = clean(title)
    words = dict.fromkeys(NORMAL[m] for m in MENTION.findall(text) if m not in IGNORE)
    entities = [(w, TYPES[w]) for w in words]
    diseases = [w for w, kind in entities if kind == "Disease"]
    relations = []
    if len(diseases) == 1:
        for target, kind in entities:
            if kind not in RELATION or (kind == "Drug" and not ASKS.search(text)):
                continue
            relations.append((diseases[0], RELATION[kind], target))
    return {"entities": entities, "relations": relations}


def summary(records):
    unique = defaultdict(set)
    diseases, departments, edges = Counter(), Counter(), Counter()
    for item in records.values():
        for term, kind in item["entities"]:
            unique[kind].add(term)
            if kind == "Disease":
                diseases[term] += 1
        departments[item["department"]] += 1
        edges.update(rel for _, rel, _ in item["relations"])
    return {
        "entity_counts": {k: len(unique[k]) for k in LEXICON},
        "relation_counts": dict(edges),
        "disease_counts": dict(diseases),
        "department_counts": dict(departments),
    }


def extract():
    """返回所选标题和过程统计。编号为表头后从 1 起算的 CSV 逻辑记录号。"""
    raw = RAW.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("internal.csv 与实验快照的 SHA-256 不符。")
    reader = csv.DictReader(io.StringIO(raw.decode("gb18030"), newline=""))
    if reader.fieldnames != ["department", "title", "ask", "answer"]:
        raise ValueError("internal.csv 表头异常。")
    filters, seen, eligible = Counter(), set(), {}
    total = 0
    for total, row in enumerate(reader, 1):
        title = clean(row["title"])
        fingerprint = title.strip(PUNCTUATION)
        if not fingerprint or len(title) > MAX_LENGTH:
            filters["empty_or_long"] += 1
            continue
        predicted = predict(title)
        if not predicted["relations"]:
            filters["no_unambiguous_link"] += 1
            continue
        if not _allowed(title):
            filters["outside_allowlist"] += 1
            continue
        if fingerprint in seen:
            filters["duplicate_title"] += 1
            continue
        seen.add(fingerprint)
        key = f"A{total:04d}"
        eligible[key] = dict(text=title, department=row["department"].strip(), **predicted)
    if total != 7644:
        raise ValueError("internal.csv 逻辑记录数与快照不符。")

    # 每个疾病、关系类型最多保留 25 条问答。同一问答的多个同类目标只占一个名额。
    # 先保留各三元组首次出现的标题，再按来源顺序补齐，避免相同提问挤掉罕见词项。
    first, repeated, seen_triples = [], [], set()
    for key, item in eligible.items():
        triples = set(item["relations"])
        (first if triples - seen_triples else repeated).append(key)
        seen_triples.update(triples)
    selected, quota = set(), Counter()
    for key in first + repeated:
        strata = {(d, rel) for d, rel, _ in eligible[key]["relations"]}
        if any(quota[s] >= MAX_PER_STRATUM for s in strata):
            filters["stratum_limit"] += 1
            continue
        selected.add(key)
        quota.update(strata)
    records = {key: val for key, val in eligible.items() if key in selected}
    stats = {
        "source_sha256": SHA256, "raw_rows": total, "eligible_count": len(eligible),
        "selected_count": len(records), "max_per_stratum": MAX_PER_STRATUM,
        "filters": dict(filters), "prelimit": summary(eligible), **summary(records),
    }
    return records, stats
