"""Constrained semantic parsing. Do not use the benchmark, COUNT, or relation cues here."""
import json

from qa_common import chat

# Every question of the same anchor type receives exactly the same candidate set.
TASKS = {
    "Disease": {"症状": "symptoms", "检查": "exams", "药品": "drugs"},
    "Symptom": {"疾病": "reverse", "检查": "via"},
}
SYSTEM = """你是中文问答标题搜索器。只做分类，不回答问题。选用户最后要查的内容，忽略排除项。
要求治疗建议、科室、剂量、发生率、费用、原因或查询对象不明确，选不支持。
问多少、几种、几个、总数时形式为计数。问哪些、有什么、分别叫什么时形式为列举。"""
EXAMPLES = {
    "Disease": """已知疾病，分清用户要的是症状（身体感觉、异常、表现、不舒服的地方）、检查（化验、影像、测试、指标、检测手段）还是药品（药物、制剂名称）。
问甲病有哪些身体表现？ {"对象":"症状","形式":"列举"}
与甲病一起被提到的药物共有多少种？ {"对象":"药品","形式":"计数"}
提及甲病的帖子里都做过什么化验？ {"对象":"检查","形式":"列举"}
关于甲病的记录提过几项检测？ {"对象":"检查","形式":"计数"}
甲病怎样治疗？ {"对象":"不支持","形式":"列举"}
标题提到甲病时写了什么药物？ {"对象":"药品","形式":"列举"}
与甲病相关的身体不适有多少类？ {"对象":"症状","形式":"计数"}""",
    "Symptom": """已知一种症状，只选最终目标。如果还要往下查项目、检验、指标等，选检查；仅查询病名才选疾病。
有乙症状的提问里都写过哪些病名？ {"对象":"疾病","形式":"列举"}
先用乙症状找病，再看相关问题里的化验项目。 {"对象":"检查","形式":"列举"}
涉及乙症状的病总共有多少种？ {"对象":"疾病","形式":"计数"}
出现乙症状该吃什么？ {"对象":"不支持","形式":"列举"}
哪些病的标题提过乙症状？ {"对象":"疾病","形式":"列举"}
谈到乙症状的那些病还涉及什么检测手段？ {"对象":"检查","形式":"列举"}""",
}


def select(question, name, kind):
    actions = TASKS[kind]
    schema = {
        "type": "object",
        "properties": {
            "对象": {"type": "string", "enum": [*actions, "不支持"]},
            "形式": {"type": "string", "enum": ["列举", "计数"]},
        },
        "required": ["对象", "形式"],
        "additionalProperties": False,
    }
    prompt = f"已知起点为{name}。用户提问：{question}\n请按上述示例输出分类 JSON。"
    raw, usage = chat(SYSTEM + "\n" + EXAMPLES[kind], prompt, max_tokens=42, schema=schema)
    try:
        choice = json.loads(raw)
        obj, form = choice["对象"], choice["形式"]
        if obj not in (*actions, "不支持") or form not in ("列举", "计数"):
            raise ValueError
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("语义选择结果无法解析") from error
    intent = actions.get(obj, "unsupported")
    decision = "不支持" if intent == "unsupported" else form + obj
    return intent, form == "计数", dict(decision=decision, model_intent=intent), usage
