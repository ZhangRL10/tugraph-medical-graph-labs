"""Local classroom API and browser interface. Start after building labs 3 and 4."""

import importlib.util
import json
import os
import sys
from functools import lru_cache
from html import escape
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from qa_common import Neo4j, TuGraph, literal

HERE = Path(__file__).resolve().parent


def load_experiment(folder):
    path = HERE / folder
    sys.path.insert(0, str(path))
    spec = importlib.util.spec_from_file_location(folder, path / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dialogue = load_experiment("03-dialogue")
trials = load_experiment("04-trials")
app = FastAPI(title="医疗图谱实验", version="1.0")


@lru_cache
def registry():
    studies = json.loads((trials.HERE / "snapshot.json").read_text(encoding="utf-8"))[
        "studies"
    ]
    return trials.Index(studies), {s["id"]: s for s in studies}


class Disease(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@app.post("/api/disease/symptoms")
def symptoms(request: Disease):
    db = TuGraph("medical_classroom_lab03")
    rows = db.query(
        f"MATCH (d:Disease {{name:{literal(request.name)}}})-[:HAS_SYMPTOM]->(s:Symptom) RETURN s.name"
    )
    return {"disease": request.name, "symptoms": sorted(r[0] for r in rows)}


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=400)
    lab: int = 3
    backend: str = "tugraph"
    mode: str = "planned"


@app.post("/api/ask")
def answer(req: Question):
    if (
        req.lab not in (3, 4)
        or req.backend not in ("tugraph", "neo4j")
        or req.mode not in ("planned", "schema", "plain", "keyword")
    ):
        raise HTTPException(400, "实验或数据库选择无效")
    try:
        graph = dialogue.GRAPH if req.lab == 3 else "registry_lab04"
        db = Neo4j() if req.backend == "neo4j" else TuGraph(graph)
        if req.lab == 3:
            out = dialogue.ask(db, req.question, req.mode)
            corpus = dialogue.records()
            out["sources"] = {
                v: corpus[v]["text"]
                for row in out["rows"]
                for v in row
                if isinstance(v, str) and v in corpus
            }
        else:
            out = trials.agent(db, *registry(), req.question)
        return out
    except (RuntimeError, ValueError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc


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


@app.get("/")
def home(lab: int = 3):
    if lab not in (3, 4):
        raise HTTPException(400)
    title = "中文医疗语料问答" if lab == 3 else "临床试验登记检索"
    sample = "高血压有哪些症状？" if lab == 3 else trials.CASES[0][0]
    body = (
        f"""<section><form><label>数据库 <select id="backend"><option value="tugraph">TuGraph</option>
    <option value="neo4j">Neo4j</option></select></label><p><input id="q" aria-label="问题" required maxlength="400"
    value="{sample}"></p><button>查询</button></form></section><article id="out" aria-live="polite"></article>
    <script>const lab={lab};</script>"""
        + r"""
    <script>
    const out=document.getElementById('out');
    function block(title,lines,code=false){const box=document.createElement('section'),h=document.createElement('h2');
    h.textContent=title;box.append(h);const p=document.createElement(code?'pre':'div');p.style.whiteSpace='pre-wrap';
    p.textContent=lines.join('\n');box.append(p);out.append(box)}
    document.querySelector('form').onsubmit=async(e)=>{e.preventDefault();const btn=e.target.querySelector('button');
    btn.disabled=true;out.textContent='正在查询…';try{const res=await fetch('/api/ask',{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({lab,question:q.value,backend:backend.value})});
    const x=await res.json();out.textContent='';if(!res.ok)throw Error(x.detail);
    if(lab===3){block('查询结果',x.rows.length?x.rows.map(r=>r.join('　')):[x.status==='rejected'?'生成的查询未通过验证':'当前图谱没有可引用的记录']);
    if(Object.keys(x.sources).length)block('语料证据',Object.entries(x.sources).map(([k,v])=>k+'　'+v));
    block('只读 Cypher',[x.query],true)}
    else{block('研究登记',x.answers.length?x.answers.map(r=>r.id+'　'+r.title+'\n'+r.primary.date+' · '+r.primary.type+' · '+r.interventions.join(' / ')+'\n'+r.field+' · '+r.text):
    [x.failure?'流程停止：'+x.failure:'当前窗口没有符合条件的登记证据']);
    for(const r of x.answers){const a=document.createElement('a');a.href=r.url;a.textContent='查看登记 '+r.id;
    const line=document.createElement('p');line.append(a);out.lastElementChild.append(line)}
    block('查询记录',[x.start+'—'+x.end+'　实际主要完成　'+x.graph_ids.length+' 项候选',x.terms,
    '模型用量 '+x.tokens+' tokens',...x.attempts.map(a=>a.query)],true)}
    }catch(err){out.textContent=err.message}finally{btn.disabled=false}}</script>"""
    )
    return layout(title, body)


@app.get("/evidence")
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


@app.get("/evaluation")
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


if __name__ == "__main__":
    if not os.getenv("TUGRAPH_PASSWORD"):
        import getpass

        os.environ["TUGRAPH_PASSWORD"] = getpass.getpass("Local TuGraph password: ")
    uvicorn.run(app, host="127.0.0.1", port=8094)
