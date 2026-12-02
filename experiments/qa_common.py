"""Local model and database clients used by the two question-answering experiments."""

import base64
import getpass
import hashlib
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def post(url, body, headers=None):
    req = Request(
        url,
        json.dumps(body, ensure_ascii=False).encode(),
        {"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urlopen(req, timeout=180) as response:
            return json.load(response)
    except HTTPError as exc:
        raise ValueError(exc.read().decode()[:800]) from exc


def chat(system, question, temperature=0, max_tokens=200, schema=None):
    formatting = (
        {}
        if schema is None
        else {"response_format": {"type": "json_object", "schema": schema}}
    )
    reply = post(
        "http://127.0.0.1:8093/v1/chat/completions",
        dict(
            model="course-qwen",
            messages=[
                dict(role="system", content=system),
                dict(role="user", content=question),
            ],
            temperature=temperature,
            max_tokens=max_tokens,
            seed=42,
            **formatting,
        ),
    )
    return reply["choices"][0]["message"]["content"].strip(), reply["usage"]


def literal(value):
    return (
        "'"
        + str(value).replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ")
        + "'"
    )


def clean_query(text):
    return (
        re.sub(r"^\s*```(?:cypher)?\s*|\s*```\s*$", "", text, flags=re.I)
        .strip()
        .rstrip(";")
    )


def readonly(text, labels):
    """Restrict generated text to one bounded MATCH/RETURN fragment of our schema."""
    query = clean_query(text)
    skeleton = re.sub(r"'[^'\\\n]*'", "''", query)
    if (
        len(query) > 1800
        or not re.fullmatch(r"MATCH\s+.+?\s+RETURN\s+.+", skeleton, re.I | re.S)
        or not re.fullmatch(r"[\w\s{}():.,=<>\-\[\]']+", skeleton, re.ASCII)
    ):
        raise ValueError("Unsupported read query")
    allowed = set(
        "match where return as distinct count order by asc desc limit and".split()
    )
    allowed.update(s.lower() for s in labels)
    for word in re.findall(r"[A-Za-z_][A-Za-z_0-9]*", skeleton):
        if word.lower() not in allowed and not re.fullmatch("[a-z]", word):
            raise ValueError("Unknown query token: " + word)
    if (
        len(re.findall(r"\bMATCH\b", skeleton, re.I)) != 1
        or len(re.findall(r"\bRETURN\b", skeleton, re.I)) != 1
    ):
        raise ValueError("One MATCH and RETURN required")
    cap = re.search(r"\bLIMIT\s+(\d+)\s*$", skeleton, re.I)
    if cap and int(cap[1]) > 100:
        raise ValueError("LIMIT exceeds 100")
    return query if cap else query + " LIMIT 100"


class TuGraph:
    def __init__(self, graph):
        self.graph = graph
        pwd = os.getenv("TUGRAPH_PASSWORD") or getpass.getpass(
            "Local TuGraph password: "
        )
        token = post("http://127.0.0.1:7070/login", {"user": "admin", "password": pwd})[
            "jwt"
        ]
        self.headers = {"Authorization": "Bearer " + token}

    def query(self, text, graph=None):
        return post(
            "http://127.0.0.1:7070/cypher",
            {"graph": graph or self.graph, "script": text},
            self.headers,
        )["result"]

    def schema(self, vertices, edges):
        desc = "Medical coursework " + self.graph
        graphs = dict(self.query("CALL dbms.graph.listGraphs()", "default"))
        if self.graph not in graphs:
            self.query(
                f"CALL dbms.graph.createGraph({literal(self.graph)},{literal(desc)},1)",
                "default",
            )
        elif json.loads(graphs[self.graph])["description"] != desc:
            raise ValueError("Graph name belongs to another project")
        existing = {
            r[0]
            for p in ("vertexLabels", "edgeLabels")
            for r in self.query(f"CALL db.{p}()")
        }
        schema = []
        for label, props in vertices.items():
            schema.append(
                dict(
                    label=label,
                    type="VERTEX",
                    primary="id",
                    properties=properties(props),
                )
            )
        for label, (src, dst, props) in edges.items():
            schema.append(
                dict(
                    label=label,
                    type="EDGE",
                    constraints=[[src, dst]],
                    properties=properties(props),
                )
            )
        missing = [s for s in schema if s["label"] not in existing]
        if missing:
            encoded = base64.b64encode(
                json.dumps({"schema": missing}).encode()
            ).decode()
            self.query(f"CALL db.importor.schemaImportor('{encoded}')")


def properties(names):
    return [dict(name=k, type="STRING") for k in names.split()]


class Neo4j:
    def __init__(self):
        pwd = os.getenv("LAB_NEO4J_PASSWORD", "local-course-demo")
        self.headers = {
            "Authorization": "Basic "
            + base64.b64encode(("neo4j:" + pwd).encode()).decode()
        }

    def query(self, text):
        reply = post(
            "http://127.0.0.1:7475/db/neo4j/tx/commit",
            {"statements": [{"statement": text}]},
            self.headers,
        )
        if reply["errors"]:
            raise ValueError(reply["errors"][0]["message"])
        return [r["row"] for r in reply["results"][0]["data"]]


def node(db, label, key, **props):
    attributes = ", ".join(f"{k}:{literal(v)}" for k, v in {"id": key, **props}.items())
    if isinstance(db, TuGraph):
        rows = db.query(
            f"MATCH (n:{label} {{id:{literal(key)}}}) RETURN "
            + ",".join("n." + k for k in props)
        )
        if rows:
            if rows != [list(props.values())]:
                raise ValueError(f"Existing {label} differs from source: {key}")
            return
        db.query(f"CREATE (n:{label} {{{attributes}}})")
    else:
        db.query(f"MERGE (n:{label} {{{attributes}}})")


def edge(db, left, key, kind, right, other, **props):
    attributes = ", ".join(f"{k}:{literal(v)}" for k, v in props.items())
    attrs = " {" + attributes + "}" if attributes else ""
    operation = "MERGE"
    if isinstance(db, TuGraph):
        rows = db.query(
            f"MATCH (a:{left} {{id:{literal(key)}}})-[e:{kind}]->(b:{right} {{id:{literal(other)}}}) RETURN "
            + (",".join("e." + k for k in props) if props else "a.id")
        )
        if (list(props.values()) if props else [key]) in rows:
            return
        operation = "CREATE"
    db.query(
        f"MATCH (a:{left} {{id:{literal(key)}}}), (b:{right} {{id:{literal(other)}}}) "
        f"{operation} (a)-[e:{kind}{attrs}]->(b)"
    )


def short_id(value):
    return hashlib.sha256(value.encode()).hexdigest()[:20]
