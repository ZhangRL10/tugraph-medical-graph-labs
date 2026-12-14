"""Original evidence and evaluation views linked from the lab reports."""

import json
from html import escape
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from qa_common import TuGraph
from .labs import dialogue

router = APIRouter()

STYLE = """body{margin:0;background:#f2f6f5;color:#172f32;font:17px/1.55 'Microsoft YaHei',sans-serif}
main{max-width:980px;margin:36px auto;padding:0 28px}nav{display:flex;gap:28px;border-bottom:1px solid #bccbc8;padding:12px 0}
a{color:#04645d}h1{font-size:34px;margin:.85em 0 .4em}h2{font-size:21px}section{background:white;border:1px solid #d1dcda;
border-radius:8px;padding:18px 24px;margin:16px 0}button{background:#08665d;color:white;border:0;border-radius:5px;padding:9px 22px;
font:inherit;cursor:pointer}input,select{padding:8px;font:inherit;border:1px solid #a4b6b2;border-radius:4px}input{width:min(90%,680px)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f5f4;padding:12px;font:14px/1.5 Consolas,monospace}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:7px 12px;border-bottom:1px solid #dbe3e1}label{margin-right:10px}"""


def layout(title, body):
    return HTMLResponse(
        '<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        + f'<title>{title}</title><style>{STYLE}</style><main><nav><a href="/?lab=3">语料问答</a>'
        '<a href="/?lab=4">试验登记检索</a><a href="/evidence">语料建图</a><a href="/evaluation">实验三验证记录</a><a href="/docs">API</a></nav>'
        + f"<h1>{title}</h1>{body}</main></html>"
    )


@router.get("/evidence")
def evidence():
    source = dialogue.records()["Q007"]
    db = TuGraph(dialogue.GRAPH)
    q = "MATCH (d:Disease)-[r:HAS_SYMPTOM]->(n:Symptom) WHERE r.qa_id='Q007' RETURN d.name,n.name,r.qa_id ORDER BY n.name"
    rows = db.query(q)
    body = (
        "<section><h2>CSV 第 7 条记录 · Q007</h2><p>"
        + escape(source["text"])
        + "</p></section>"
    )
    body += (
        "<section><h2>原词与规范名称</h2><p>"
        + "　 ·　 ".join(
            escape(a) + " → " + escape(dialogue.NORMAL.get(a, a))
            for a, _ in source["entities"]
        )
        + "</p></section>"
    )
    body += (
        "<section><h2>TuGraph 实时回查</h2><pre>"
        + escape(q)
        + "</pre><table><tr><th>疾病</th><th>反应或表现</th><th>来源</th></tr>"
    )
    for row in rows:
        body += (
            "<tr>" + "".join("<td>" + escape(str(v)) + "</td>" for v in row) + "</tr>"
        )
    return layout("从语料原句到图中的关系", body + "</table></section>")


@router.get("/evaluation")
def evaluation():
    result = json.loads((dialogue.HERE / "results.json").read_text(encoding="utf-8"))
    ext = json.loads((dialogue.HERE / "extraction.json").read_text(encoding="utf-8"))

    def table(head, rows):
        return (
            "<table><tr>"
            + "".join(f"<th>{escape(str(v))}</th>" for v in head)
            + "</tr>"
            + "".join(
                "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>"
                for row in rows
            )
            + "</table>"
        )

    g = result["graph"]
    body = f"<section><h2>建图验收</h2>课堂图 {result['classroom']['nodes']} 个节点、6 条关系。语料图 {g['nodes']} 个节点、{g['edges']} 条带证据关系。Python 连接结果为 {result['connection'][0][0]}。</section>"
    body += (
        "<section><h2>Text2Cypher 对照</h2>"
        + table(
            ["方法", "实际执行", "答案及来源完全一致"],
            [
                [
                    k,
                    sum(x["status"] == "executed" for x in rows),
                    str(sum(x["correct"] for x in rows)) + " / " + str(len(rows)),
                ]
                for k, rows in result["runs"].items()
            ],
        )
        + "</section>"
    )
    body += (
        "<section><h2>同一留出集上的抽取 F1</h2>"
        + table(
            ["提示词", "温度", "实体", "关系"],
            [
                [
                    "词典规则",
                    "—",
                    round(ext["rule"]["entities"]["f1"], 3),
                    round(ext["rule"]["relations"]["f1"], 3),
                ]
            ]
            + [
                [
                    r["prompt"],
                    r["temperature"],
                    round(r["entities"]["f1"], 3),
                    round(r["relations"]["f1"], 3),
                ]
                for r in ext["runs"]
            ],
        )
        + "</section>"
    )
    return layout("实验三验证记录", body)
