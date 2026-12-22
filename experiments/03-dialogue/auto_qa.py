"""Question answering on the separate, automatically extracted title graph."""
import json
import re

from auto_graph import GRAPH, KINDS, TARGET, TuGraph
from auto_corpus import LEXICON, normalize
from qa_common import chat, literal, readonly, clean_query
from semantic import select

MODES = ("keyword", "plain", "schema", "guided", "planned")
LABELS = {*KINDS, *TARGET, "name", "qa_id", "total", "source", "answer"}
DIRECT = (
    "将问题转成一条只读 Cypher，直接输出 MATCH 查询，无解释。"
    "只按语料共现回答，不做诊疗推断。没有对应关系输出 NO_EVIDENCE。"
    "节点实体用 name 属性匹配，名称使用单引号。列表返回 DISTINCT n.name,r.qa_id，"
    "若先按症状反查疾病再查检查，返回 DISTINCT n.name,r.qa_id,h.qa_id，"
    "其中 r 是检查关系，h 是症状关系。计数仅返回 count(DISTINCT n.name)。"
)
SCHEMA = (
    "\n图结构：(:Disease)-[:MENTIONS_SYMPTOM]->(:Symptom)；"
    "(:Disease)-[:MENTIONS_EXAM]->(:Examination)；(:Disease)-[:ASKS_ABOUT]->(:Drug)。"
    "节点属性 name，关系属性 qa_id。"
)
EXAMPLES = """
用问题中的真实名称替换示意词。禁止猜测其他病名和标识号。只输出一行。
查示例病的症状
MATCH (d:Disease {name:'示例病'})-[r:MENTIONS_SYMPTOM]->(n:Symptom) RETURN DISTINCT n.name,r.qa_id
查示例病的检查或指标
MATCH (d:Disease {name:'示例病'})-[r:MENTIONS_EXAM]->(n:Examination) RETURN DISTINCT n.name,r.qa_id
查示例病的药名
MATCH (d:Disease {name:'示例病'})-[r:ASKS_ABOUT]->(n:Drug) RETURN DISTINCT n.name,r.qa_id
和示例症状一起出现的病名
MATCH (s:Symptom {name:'示例症状'})<-[r:MENTIONS_SYMPTOM]-(n:Disease) RETURN DISTINCT n.name,r.qa_id
与示例症状同现的疾病提到什么检查
MATCH (s:Symptom {name:'示例症状'})<-[h:MENTIONS_SYMPTOM]-(d:Disease)-[r:MENTIONS_EXAM]->(n:Examination) RETURN DISTINCT n.name,r.qa_id,h.qa_id
"""
INTENTS = ("symptoms", "exams", "drugs", "reverse", "via", "unsupported")
PLAN = (
    "只输出 JSON，给问题选择查询意图。symptoms 表示疾病对应的症状表现；"
    "exams 表示疾病对应的检查或指标；drugs 表示疾病标题询问的药物名称；"
    "reverse 表示从症状反查疾病；via 表示先从症状反查疾病再查询它们的检查；"
    "不支持治疗建议、药物剂量、科室等，选 unsupported。"
)
FORMAT = dict(type="object", properties={"intent": dict(type="string", enum=list(INTENTS))},
              required=["intent"], additionalProperties=False)
UNSUPPORTED = re.compile("剂量|怎么吃|能吃|用量|治疗方案|用法|应该|如何治|怎么治|处方|推荐|科室|挂什么科|哪家医院|发病率|患病率|多少钱|诊断|能否|治愈|预后|确诊|原因|病因|多大概率|几天|有危险|怎么办")
COUNT = re.compile("多少|几种|数量|几类|计数|几项|几个")
# Longest non-overlapping match across categories (e.g. a test can contain a disease name).
SURFACES = {term: kind for kind, terms in LEXICON.items() for term in terms}
TERMS = re.compile("|".join(map(re.escape, sorted(SURFACES, key=lambda x: (-len(x), x)))))
RELATIONS = {"symptoms": "MENTIONS_SYMPTOM", "exams": "MENTIONS_EXAM", "drugs": "ASKS_ABOUT"}


def terms(question):
    return {(normalize(t), SURFACES[t]) for t in TERMS.findall(question)
            if SURFACES[t] in ("Disease", "Symptom")}


def template(key, intent, count=False):
    ident = literal(key)
    if intent == "reverse":
        pattern = f"(s:Symptom {{name:{ident}}})<-[r:MENTIONS_SYMPTOM]-(n:Disease)"
    elif intent == "via":
        pattern = (f"(s:Symptom {{name:{ident}}})<-[h:MENTIONS_SYMPTOM]-(d:Disease)"
                   "-[r:MENTIONS_EXAM]->(n:Examination)")
    else:
        rel = RELATIONS[intent]
        pattern = f"(d:Disease {{name:{ident}}})-[r:{rel}]->(n:{TARGET[rel]})"
    result = "count(DISTINCT n.name)" if count else "DISTINCT n.name,r.qa_id"
    if intent == "via" and not count:
        result += ",h.qa_id"
    return f"MATCH {pattern} RETURN {result}"


def plan(question, mode):
    if mode == "guided":
        mentions = terms(question)
        name, kind = next(iter(mentions)) if len(mentions) == 1 else ("", "")
        form = ("统计问题，仅返回 count(DISTINCT n.name)。" if COUNT.search(question)
                else "列举问题，返回名称和关系来源编号，不要计数。")
        hint = f"提及实体：{kind}，name={literal(name)}。{form}仅输出查询。"
        response, usage = chat(DIRECT + SCHEMA + EXAMPLES, question + "\n" + hint, max_tokens=155)
        return clean_query(response), usage, {}
    if mode in ("schema", "plain"):
        query, usage = chat(DIRECT + (SCHEMA if mode == "schema" else ""), question, max_tokens=155)
        return clean_query(query), usage, {}
    matches = terms(question)
    if len(matches) != 1:
        return "NO_EVIDENCE", {}, {"reason": "须指定一个图谱内的疾病或症状名称"}
    name, kind = matches.pop()
    if mode == "keyword":
        intent = next((k for word, k in (("症状", "symptoms"), ("检查", "exams"), ("药品", "drugs"))
                       if word in question and kind == "Disease"), "unsupported")
        return (template(name, intent) if intent in RELATIONS else "NO_EVIDENCE"), {}, {}
    if mode not in ("planned", "cues_only", "semantic"):
        raise ValueError("Unknown QA mode")
    if UNSUPPORTED.search(question):
        return "NO_EVIDENCE", {}, {"reason": "仅支持语料关系查询，不提供诊疗推断"}
    if mode == "semantic":
        intent, count, meta, usage = select(question, name, kind)
        if intent == "unsupported":
            return "NO_EVIDENCE", usage, dict(**meta, reason="模型未找到可支持此问题的图查询。")
        return template(name, intent, count), usage, meta
    # Both ablation arms use the same entity, wording, and output constraints.
    if kind == "Symptom":
        hint = "via" if re.search("检查|检验|指标|检测|化验", question) else (
            "reverse" if re.search("病|疾病|病名", question) else None)
    else:
        cues = {"symptoms": "症状|表现|不适", "exams": "检查|指标|检验|化验|检测", "drugs": "药"}
        hints = [k for k, regex in cues.items() if re.search(regex, question)]
        hint = hints[0] if len(hints) == 1 else None
    if mode == "cues_only":  # Offline control, no call or model fallback.
        intent, usage = hint or "unsupported", {}
        meta = dict(intent=intent)
    else:
        raw, usage = chat(PLAN, question, max_tokens=40, schema=FORMAT)
        model_intent = json.loads(raw)["intent"]
        intent = hint or model_intent
        meta = dict(model_intent=model_intent, intent=intent, corrected=intent != model_intent)
    allowed = RELATIONS if kind == "Disease" else ("reverse", "via")
    if intent not in allowed:
        return "NO_EVIDENCE", usage, meta
    return template(name, intent, bool(COUNT.search(question))), usage, meta


def execute(db, query):
    if query.upper() == "NO_EVIDENCE":
        return dict(query=query, rows=[], status="abstain")
    try:
        safe = readonly(query, LABELS)
        if safe.count("[") > 2 or "," in re.split(r"\bRETURN\b", safe, flags=re.I)[0]:
            raise ValueError("Expected one connected pattern of at most two hops")
        rows = db.query(safe)
        # Only expose the scalar count or a name and original source IDs.
        for row in rows:
            if len(row) == 1 and type(row[0]) is int:
                continue
            if not (len(row) in (2, 3) and isinstance(row[0], str) and all(
                    isinstance(v, str) and re.fullmatch(r"A\d{4}", v) for v in row[1:])):
                raise ValueError("Unexpected result columns")
        return dict(query=safe, rows=rows, status="executed")
    except (ValueError, KeyError, IndexError) as exc:
        # Do not archive database diagnostics that may contain internal paths.
        return dict(query=query, rows=[], status="rejected",
                    error="查询结构、结果列或数据库执行未通过检查", error_type=type(exc).__name__)


def answer(db, question, mode="planned", interactive=True):
    if db.graph != GRAPH:
        raise ValueError("Wrong graph for automatic QA")
    if interactive and UNSUPPORTED.search(question):
        return dict(dataset="auto", query="NO_EVIDENCE", rows=[], sources={}, status="abstain",
                    reason="语料图只呈现共现关系，无法给出医学结论或诊疗建议。")
    query, usage, meta = plan(question, mode)
    if interactive and mode in ("plain", "schema", "guided") and query != "NO_EVIDENCE":
        # A syntactically valid query can silently count the whole graph.
        mentions = terms(question)
        aggregate = bool(re.search(r"\bcount\s*\(", query, re.I))
        if (len(mentions) != 1 or literal(next(iter(mentions))[0]) not in query
                or aggregate != bool(COUNT.search(question))):
            return dict(dataset="auto", query=query, rows=[], sources={}, status="rejected",
                        usage=usage, error="生成查询缺少实体约束或返回形式不符，请改用意图与模板。")
    result = dict(dataset="auto", usage=usage, **meta, **execute(db, query))
    if interactive:
        ids = {v for row in result["rows"] for v in row[1:]}
        sources = {}
        if ids:
            values = ",".join(literal(k) for k in sorted(ids))
            rows = db.query("MATCH (d:Disease)-[r]->(n) WHERE r.qa_id IN [" + values
                            + "] RETURN r.qa_id,r.evidence")
            sources = {k: text for k, text in rows if k in ids}
            if ids != set(sources):
                raise ValueError("Missing source records")
        result["sources"] = sources
    return result
