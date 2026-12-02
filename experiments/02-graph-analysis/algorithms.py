"""Unweighted, undirected analysis of a graph exported from TuGraph."""

import random
from zlib import crc32

import numpy as np
from gensim.models import Word2Vec
from scipy.sparse import csr_matrix


def adjacency(node_ids, edges):
    index = {node: i for i, node in enumerate(node_ids)}
    neighbors = [set() for _ in node_ids]
    for left, right in edges:
        i, j = index[left], index[right]
        neighbors[i].add(j)
        neighbors[j].add(i)
    return [sorted(row) for row in neighbors]


def pagerank(neighbors, damping=0.85, tolerance=1e-10, limit=250):
    degree = np.array([len(row) for row in neighbors])
    starts = np.r_[0, np.cumsum(degree)]
    indices = np.concatenate([np.asarray(row, dtype=int) for row in neighbors])
    matrix = csr_matrix((np.ones(len(indices)), indices, starts), shape=(len(degree), len(degree)))
    scores = np.full(len(degree), 1 / len(degree))
    for iteration in range(1, limit + 1):
        incoming = matrix.T @ (scores / np.maximum(degree, 1))
        next_scores = damping * (incoming + scores[degree == 0].sum() / len(degree))
        next_scores += (1 - damping) / len(degree)
        delta = float(np.abs(next_scores - scores).sum())
        scores = next_scores
        if delta < tolerance:
            if not np.isclose(scores.sum(), 1):
                raise ValueError("PageRank mass check failed")
            return scores, iteration, delta
    raise ValueError("PageRank did not converge")


def stable_hash(word):
    return crc32(word.encode("utf-8"))


def node2vec(nodes, neighbors, *, seed, p, q, walks, length, dimensions, window, epochs):
    """Rejection sampling of node2vec's second-order transition probabilities."""
    rng = random.Random(seed)
    lookup = [set(row) for row in neighbors]
    bound = max(1 / p, 1, 1 / q)
    order = list(range(len(nodes)))
    corpus = []
    for _ in range(walks):
        rng.shuffle(order)
        for start in order:
            walk = [start]
            while len(walk) < length and neighbors[walk[-1]]:
                options = neighbors[walk[-1]]
                candidate = rng.choice(options)
                if len(walk) > 1:
                    previous = walk[-2]
                    if candidate == previous:
                        weight = 1 / p
                    elif candidate in lookup[previous]:
                        weight = 1
                    else:
                        weight = 1 / q
                    if rng.random() * bound >= weight:
                        continue
                walk.append(candidate)
            corpus.append([nodes[i] for i in walk])
    model = Word2Vec(corpus, vector_size=dimensions, window=window, min_count=1,
                     sg=1, negative=5, sample=0, workers=1, epochs=epochs,
                     seed=seed, hashfxn=stable_hash)
    return np.stack([model.wv[node] for node in nodes])
