"""Verify the SIDER pilot, run PageRank and node2vec, and record inspectable evidence."""

import json
from tempfile import NamedTemporaryFile
from pathlib import Path

import numpy as np

from algorithms import adjacency, node2vec, pagerank
from sider_graph import GRAPH, HERE, connect, import_verified

ANCHOR = "CID100003672"  # ibuprofen
TRAINING = dict(seed=42, p=1.0, q=2.0, walks=6, length=32, dimensions=64, window=5, epochs=6)
OUTPUT = HERE.parents[1] / "data" / "processed" / GRAPH


def main(*, save_report=True):
    query = connect()
    records = import_verified(query)
    drugs = dict(records["Drug"])
    reactions = dict(records["Reaction"])
    if drugs.keys() & reactions.keys():
        raise ValueError("Drug and reaction identifiers overlap")
    nodes = sorted(drugs) + sorted(reactions)
    neighbors = adjacency(nodes, records["LISTS"])
    degree = [len(row) for row in neighbors]
    if min(degree) < 1 or sum(degree) != 2 * len(records["LISTS"]):
        raise ValueError("Isolated node or edge count mismatch")

    native_query = ("CALL algo.pagerank(30) YIELD node, pr "
                    "RETURN node.id AS id, node.name AS name, pr ORDER BY pr DESC LIMIT 5")
    native = query(native_query)
    scores, iterations, delta = pagerank(neighbors)
    names = drugs | reactions
    rankings = {}
    for label, group in [("Drug", range(len(drugs))), ("Reaction", range(len(drugs), len(nodes)))]:
        by_degree = sorted(group, key=lambda i: (-degree[i], nodes[i]))
        degree_rank = {i: rank for rank, i in enumerate(by_degree, start=1)}
        best = sorted(group, key=lambda i: (-scores[i], nodes[i]))[:5]
        rankings[label] = [dict(id=nodes[i], name=names[nodes[i]], score=float(scores[i]),
                                degree=degree[i], degree_rank=degree_rank[i]) for i in best]

    print("Training node2vec on the verified TuGraph graph...", flush=True)
    vectors = node2vec(nodes, neighbors, **TRAINING)
    norms = np.linalg.norm(vectors, axis=1)
    if not np.isfinite(vectors).all() or np.any(norms == 0):
        raise ValueError("Invalid embedding")
    anchor = nodes.index(ANCHOR)
    similarity = (vectors[:len(drugs)] @ vectors[anchor]) / (norms[:len(drugs)] * norms[anchor])
    nearest = sorted((i for i in range(len(drugs)) if i != anchor),
                     key=lambda i: (-similarity[i], nodes[i]))[:5]
    anchor_neighbors = set(neighbors[anchor])
    top_drugs = []
    for i in nearest:
        other = set(neighbors[i])
        common = len(anchor_neighbors & other)
        top_drugs.append(dict(id=nodes[i], name=drugs[nodes[i]], cosine=float(similarity[i]),
                              degree=degree[i], shared=common, jaccard=common / len(anchor_neighbors | other)))

    one_hop = f"MATCH (a:Drug {{id:'{ANCHOR}'}})-[:LISTS]->(r:Reaction) RETURN r.id, r.name ORDER BY r.id"
    other_id = top_drugs[0]["id"]
    shared_query = (f"MATCH (a:Drug {{id:'{ANCHOR}'}})-[:LISTS]->(r:Reaction)"
                    f"<-[:LISTS]-(b:Drug {{id:'{other_id}'}}) RETURN r.id, r.name ORDER BY r.id")
    evidence = {}
    for key, script, expected in [
        ("anchor_reactions", one_hop, anchor_neighbors),
        ("shared_reactions", shared_query, anchor_neighbors.intersection(neighbors[nearest[0]])),
    ]:
        rows = query(script)
        expected_rows = sorted([nodes[i], reactions[nodes[i]]] for i in expected)
        if rows != expected_rows:
            raise ValueError(f"Cypher result differs from the analyzed graph: {key}")
        evidence[key] = dict(query=script, count=len(rows), first_five=rows[:5])

    leading = rankings["Reaction"][0]
    coverage_query = (f"MATCH (d:Drug)-[:LISTS]->(r:Reaction {{id:'{leading['id']}'}}) "
                      "RETURN count(DISTINCT d.id) AS drugs")
    if query(coverage_query) != [[leading["degree"]]]:
        raise ValueError("Degree of the leading reaction differs from its Cypher coverage")
    evidence["leading_reaction"] = dict(query=coverage_query, count=leading["degree"])

    result = dict(graph=GRAPH, counts={label: len(rows) for label, rows in records.items()},
                  isolated_nodes=degree.count(0), native_pagerank=dict(query=native_query, rows=native),
                  symmetric_pagerank=dict(damping=0.85, tolerance=1e-10, iterations=iterations,
                                          l1_delta=delta, rankings=rankings),
                  node2vec=dict(**TRAINING, negative=5, workers=1, vectors=list(vectors.shape),
                                anchor=ANCHOR, nearest=top_drugs), cypher=evidence)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=OUTPUT, suffix=".npz", delete=False) as staged:
        np.savez_compressed(staged, ids=np.asarray(nodes), vectors=vectors)
    Path(staged.name).replace(OUTPUT / "embeddings.npz")
    if not save_report:
        return {"counts": result["counts"], "vectors": result["node2vec"]["vectors"],
                "iterations": iterations, "nearest": top_drugs}
    result_path = HERE / "results.json"
    result_path.with_suffix(".tmp").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    result_path.with_suffix(".tmp").replace(result_path)
    print(f"Verified {len(nodes)} vectors. See {result_path.name} for rankings and evidence.")


if __name__ == "__main__":
    main()
