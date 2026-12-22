"""Single-origin FastAPI application for the four medical graph labs."""

import getpass
import os
from contextlib import asynccontextmanager
from typing import Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from typing_extensions import Annotated
from sqlalchemy import update

from . import labs, reference, store
from .store import identity, record
from qa_common import TuGraph, literal

DIST = store.ROOT / "frontend/dist"


@asynccontextmanager
async def lifespan(app):
    # This local application uses one server process.
    with store.engine.begin() as conn:
        conn.execute(
            update(store.runs)
            .where(store.runs.c.status == "running")
            .values(
                status="interrupted",
                result={"detail": "上次服务退出时查询未完成，请先检查数据状态"},
            )
        )
    yield


app = FastAPI(title="医疗图谱实验平台", version="2.0", lifespan=lifespan)
app.include_router(store.router)
app.include_router(reference.router)
app.mount(
    "/assets", StaticFiles(directory=DIST / "assets", check_dir=False), name="assets"
)


@app.middleware("http")
async def local_only(request: Request, call_next):
    if (
        request.method == "POST"
        and request.headers.get("sec-fetch-site") == "cross-site"
    ):
        return JSONResponse({"detail": "请从本机平台页面提交"}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def index():
    if not (DIST / "index.html").exists():
        raise HTTPException(
            503,
            "请在项目根目录执行 npm --prefix frontend ci 和 npm --prefix frontend run build",
        )
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


class Disease(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]


@app.post("/api/disease/symptoms")
def symptoms(request: Disease, user=Depends(identity)):
    def query():
        db = TuGraph("medical_classroom_lab03")
        script = f"MATCH (d:Disease {{name:{literal(request.name)}}})-[:HAS_SYMPTOM]->(s:Symptom) RETURN s.name"
        return {
            "disease": request.name,
            "symptoms": sorted(row[0] for row in db.query(script)),
            "query": script,
        }

    return record(user, 3, "tugraph", "symptoms", request.name, query)


class Question(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
    ]
    lab: Literal[3, 4] = 3
    dataset: Literal["reference", "auto"] = "reference"
    backend: Literal["tugraph", "neo4j"] = "tugraph"
    mode: Literal["planned", "schema", "guided", "plain", "keyword", "semantic", "adaptive"] = "planned"


@app.post("/api/ask")
def answer(req: Question, user=Depends(identity)):
    if req.mode in ("guided", "semantic", "adaptive") and (req.lab != 3 or req.dataset != "auto"):
        raise HTTPException(422, "该模式仅用于实验三自动语料图")
    return record(
        user,
        req.lab,
        req.backend,
        req.mode if req.lab == 3 else "GraphRAG",
        req.question,
        lambda: labs.ask(req),
    )


@app.get("/api/overview")
def overview():
    return {lab: labs.counts(lab) for lab in labs.GRAPHS}


@app.get("/api/dialogue/overview")
def dialogue_overview():
    """Archived graph-quality and question benchmark, separate from live answers."""
    return labs.dialogue_overview()


@app.get("/api/network")
def network():
    db = TuGraph(labs.sample.GRAPH)
    return db.query(
        "MATCH (d:Drug)-[:LISTS]->(r:Reaction) RETURN d.name,r.name ORDER BY d.name,r.name"
    )


@app.post("/api/train")
def train(user=Depends(identity)):
    return record(user, 2, "tugraph", "train", "Node2Vec 向量训练与校验", labs.train)


@app.get("/api/drugs/{lab}")
def choices(lab: int):
    if lab not in (1, 2):
        raise HTTPException(404)
    return labs.drugs(lab)


class Analysis(BaseModel):
    action: Literal["explore", "pagerank", "node2vec"]
    drug: str = Field(default=labs.analysis.ANCHOR, pattern=r"^CID[0-9]{9}$")


@app.post("/api/analysis")
def analyze(req: Analysis, user=Depends(identity)):
    lab = 1 if req.action == "explore" else 2
    title = {
        "explore": "药品反应查询",
        "pagerank": "PageRank 中心性排名",
        "node2vec": "Node2Vec 药品近邻",
    }[req.action]

    def operation():
        if lab == 1:
            return labs.explore(req.drug)
        return labs.algorithm(req.action, req.drug)

    if req.action != "pagerank":
        title += " · " + dict(labs.drugs(lab)).get(req.drug, req.drug)
    return record(user, lab, "tugraph", req.action, title, operation)


@app.post("/api/import/{lab}")
def load_data(lab: int, user=Depends(identity)):
    if lab not in labs.GRAPHS:
        raise HTTPException(404)
    return record(
        user,
        lab,
        "tugraph" if lab < 3 else "TuGraph + Neo4j",
        "import",
        f"实验 {lab} · 数据导入与校验",
        lambda: labs.import_lab(lab),
    )


class Edit(BaseModel):
    kind: Literal["Drug", "Reaction"] = "Drug"
    action: Literal["create", "rename", "remove", "link", "unlink", "note"]
    key: str = Field(default="", pattern="^[a-f0-9]{32}$")
    target: str = Field(default="", pattern="^[a-f0-9]{32}$")
    value: str = Field(default="", max_length=80, pattern=r"^[^\x00-\x1f]*$")


@app.get("/api/workspace")
def workspace(user=Depends(identity)):
    return labs.workspace(user["id"])


@app.post("/api/workspace")
def edit(data: Edit, user=Depends(identity)):
    labels = {
        "create": "新增节点",
        "rename": "修改节点",
        "remove": "删除节点",
        "link": "新增关联",
        "unlink": "删除关联",
        "note": "修改关联",
    }
    return record(
        user,
        1,
        "tugraph",
        "edit",
        labels[data.action] + " " + data.value,
        lambda: labs.workspace(user["id"], data),
    )


@app.get("/api/evaluation/{lab}")
def evaluation(lab: int):
    if lab not in labs.GRAPHS:
        raise HTTPException(404)
    module = [labs.sample, labs.analysis, labs.dialogue, labs.trials][lab - 1]
    return labs.read_json(module.HERE / "results.json")


def start():
    if not os.getenv("TUGRAPH_PASSWORD"):
        os.environ["TUGRAPH_PASSWORD"] = getpass.getpass("Local TuGraph password: ")
    uvicorn.run(app, host="127.0.0.1", port=8094)


if __name__ == "__main__":
    start()
