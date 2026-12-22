"""Local identities, sessions and per-user query snapshots."""

import hashlib
import hmac
import logging
import os
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import (
    JSON,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.exc import IntegrityError

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = Path(os.getenv("LAB_DATA_DIR", ROOT / "data/platform"))
DIRECTORY.mkdir(parents=True, exist_ok=True)
engine = create_engine(
    "sqlite:///" + (DIRECTORY / "history.sqlite3").as_posix(),
    connect_args={"timeout": 15, "check_same_thread": False},
)
meta = MetaData()
users = Table(
    "users",
    meta,
    Column("id", Integer, primary_key=True),
    Column("name", String, unique=True),
    Column("digest", String),
)
sessions = Table(
    "sessions",
    meta,
    Column("token", String, primary_key=True),
    Column("uid", ForeignKey(users.c.id)),
    Column("expires", Float),
)
runs = Table(
    "runs",
    meta,
    Column("id", Integer, primary_key=True),
    Column("uid", ForeignKey(users.c.id)),
    Column("created", Float),
    Column("lab", Integer),
    Column("backend", String),
    Column("mode", String),
    Column("question", String),
    Column("status", String),
    Column("ms", Integer),
    Column("tokens", Integer),
    Column("result", JSON),
)
Index("owner_history", runs.c.uid, runs.c.id)
meta.create_all(engine)
router = APIRouter(prefix="/api")
COOKIE = "graph_session"
TTL = 30 * 86400


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(conn, response, uid):
    raw = secrets.token_urlsafe(32)
    conn.execute(delete(sessions).where(sessions.c.expires <= time.time()))
    conn.execute(
        insert(sessions).values(
            token=token_hash(raw), uid=uid, expires=time.time() + TTL
        )
    )
    response.set_cookie(COOKIE, raw, max_age=TTL, httponly=True, samesite="strict")


def identity(request: Request, response: Response):
    token = token_hash(request.cookies.get(COOKIE, ""))
    with engine.begin() as conn:
        current = (
            conn.execute(
                select(users.c.id, users.c.name)
                .join(sessions)
                .where(sessions.c.token == token, sessions.c.expires > time.time())
            )
            .mappings()
            .first()
        )
        if current:
            return dict(current)
        uid = conn.execute(insert(users).values(name=None)).inserted_primary_key[0]
        issue(conn, response, uid)
        return {"id": uid, "name": None}


@router.get("/me")
def me(user=Depends(identity)):
    return user


class Credentials(BaseModel):
    name: str = Field(pattern=r"^[\w-]{2,30}$")
    password: str = Field(min_length=8, max_length=128)


def password_digest(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt.encode(), n=16384, r=8, p=1
    ).hex()


@router.post("/account/{action}")
def account(
    action: str,
    request: Request,
    response: Response,
    data: Credentials,
    user=Depends(identity),
):
    with engine.begin() as conn:
        if action == "register":
            if user["name"]:
                raise HTTPException(409, "请先退出当前账户")
            salt = secrets.token_hex(16)
            digest = salt + ":" + password_digest(data.password, salt)
            uid = user["id"]
            try:
                changed = conn.execute(
                    update(users)
                    .where(users.c.id == uid, users.c.name.is_(None))
                    .values(name=data.name, digest=digest)
                )
                if not changed.rowcount:
                    raise HTTPException(409, "账户已注册")
            except IntegrityError:
                raise HTTPException(409, "该用户名已存在") from None
            conn.execute(delete(sessions).where(sessions.c.uid == uid))
        elif action == "login":
            row = conn.execute(select(users).where(users.c.name == data.name)).first()
            if not row:
                raise HTTPException(401, "用户名或密码错误")
            salt, digest = row.digest.split(":")
            if not hmac.compare_digest(password_digest(data.password, salt), digest):
                raise HTTPException(401, "用户名或密码错误")
            uid = row.id
        else:
            raise HTTPException(404)
        conn.execute(
            delete(sessions).where(
                sessions.c.token == token_hash(request.cookies.get(COOKIE, ""))
            )
        )
        issue(conn, response, uid)
        return {"id": uid, "name": data.name}


@router.post("/logout")
def logout(request: Request, response: Response):
    with engine.begin() as conn:
        conn.execute(
            delete(sessions).where(
                sessions.c.token == token_hash(request.cookies.get(COOKIE, ""))
            )
        )
    response.delete_cookie(COOKIE)
    return {"ok": True}


def record(user, lab, backend, mode, question, operation):
    start = time.time()
    with engine.begin() as conn:
        key = conn.execute(
            insert(runs).values(
                uid=user["id"],
                created=start,
                lab=lab,
                backend=backend,
                mode=mode,
                question=question,
                status="running",
                tokens=0,
                ms=0,
            )
        ).inserted_primary_key[0]
    failed = False
    try:
        result = operation()
        status = result.get("status", "executed")
        if result.get("failure"):
            status = "failed"
    except Exception as error:
        failed = True
        status = "failed"
        if isinstance(error, HTTPException):
            message = error.detail
        elif isinstance(error, ValueError) and str(error).startswith(
            ("问题需要", "当前登记窗口")
        ):
            message = str(error)
        else:
            logging.exception("Lab operation failed, record %s", key)
            message = "执行失败，请检查数据库、数据集和本地模型服务"
        result = {"detail": message}
    if mode in ("planned", "schema", "guided", "plain", "semantic", "adaptive", "GraphRAG") and (
        result.get("dataset") != "auto" or result.get("usage")
    ):
        result["model"] = "Qwen2.5-1.5B-Instruct · Q4_K_M"
    tokens = result.get("tokens", result.get("usage", {}).get("total_tokens", 0))
    elapsed = round((time.time() - start) * 1000)
    with engine.begin() as conn:
        conn.execute(
            update(runs)
            .where(runs.c.id == key)
            .values(status=status, result=result, ms=elapsed, tokens=tokens)
        )
    if failed:
        raise HTTPException(400, result["detail"])
    return {**result, "record_id": key, "elapsed_ms": elapsed}


@router.get("/history")
def history(
    user=Depends(identity),
    page: int = Query(1, ge=1),
    size: int = Query(12, ge=1, le=50),
    lab: int = 0,
    q: str = Query("", max_length=400),
):
    where = [runs.c.uid == user["id"]]
    if lab:
        where.append(runs.c.lab == lab)
    if q.strip():
        where.append(runs.c.question.contains(q.strip(), autoescape=True))
    columns = [c for c in runs.c if c.name not in ("result", "uid")]
    with engine.connect() as conn:
        total = conn.scalar(select(func.count()).select_from(runs).where(*where))
        items = conn.execute(
            select(*columns)
            .where(*where)
            .order_by(runs.c.id.desc())
            .limit(size)
            .offset((page - 1) * size)
        ).mappings()
        return {"total": total, "items": list(map(dict, items))}


@router.get("/history/{key}")
def detail(key: int, user=Depends(identity)):
    with engine.connect() as conn:
        item = (
            conn.execute(select(runs).where(runs.c.uid == user["id"], runs.c.id == key))
            .mappings()
            .first()
        )
        if not item:
            raise HTTPException(404, "找不到记录")
        return dict(item)
