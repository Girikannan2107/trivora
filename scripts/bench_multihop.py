"""Passage-retrieval benchmark of Echo's retrieval on the standard multi-hop QA sets used by HippoRAG 2.

Datasets: MuSiQue, 2WikiMultiHopQA and HotpotQA, 1,000 questions each, with the corpora published by the
HippoRAG authors (``reproduce/dataset`` in https://github.com/OSU-NLP-Group/HippoRAG). Metric: passage recall@k,
the share of a question's gold supporting passages found in the top k, averaged over questions (the
protocol of HippoRAG 2, gold passages chosen the same way as its ``main.py``).

Echo is run as it ships, with no model keys: ``retrieval.search`` unchanged (BM25 with concept expansion,
the local hashing vectors, the phrase graph with Personalized PageRank, RRF fusion and the coverage rerank).
Each passage is indexed like a one-chunk document: title = passage title, phrases from the text, vector of
"title · section\\ntext", exactly as ``pipeline.py`` does. Only two functions are swapped, for memory and
speed, by equivalents checked against the originals on a small corpus before every run (``--check``):

* ``run_ppr``: the same iteration on a sparse matrix (the dense matrix would need ~13 GB for MuSiQue);
* ``bm25``: the same formula over an inverted index.

Usage (from the repository root)::

    python scripts/bench_multihop.py --data ../HippoRAG/reproduce/dataset --out docs/BENCHMARK_MULTIHOP.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import resource
import sys
import time
from collections import Counter, defaultdict
from typing import Dict, List

import numpy as np
from scipy import sparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backend"))
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
for k in ("GEMMA_API_KEY", "EMBEDDING_API_KEY", "TRANSLATOR_API_KEY"):  # the no-key product, on purpose
    os.environ[k] = ""

from app import retrieval  # noqa: E402
from app.embeddings import Embedder  # noqa: E402

ORIG_PPR, ORIG_BM25 = retrieval.run_ppr, retrieval.bm25
DATASETS = ["musique", "2wikimultihopqa", "hotpotqa"]


# ---- data ------------------------------------------------------------------

def gold_passages(sample: Dict, name: str) -> List[str]:
    if "supporting_facts" in sample:
        titles = {t for t, _ in sample["supporting_facts"]}
        sep = "" if name.startswith("hotpotqa") else " "
        gold = [t + "\n" + sep.join(sents) for t, sents in sample["context"] if t in titles]
    else:
        gold = [p["title"] + "\n" + (p.get("text") or p["paragraph_text"])
                for p in sample["paragraphs"] if p.get("is_supporting", True)]
    return list(dict.fromkeys(gold))


def load(data_dir: str, name: str, limit: int = 0):
    qs = json.load(open(os.path.join(data_dir, f"{name}.json")))
    corpus = json.load(open(os.path.join(data_dir, f"{name}_corpus.json")))
    if limit:
        qs = qs[:limit]
    return qs, corpus


# ---- Echo index for a corpus ---------------------------------------------------

def build(corpus: List[Dict], dense_graph: bool = False) -> retrieval.Index:
    emb = Embedder()
    rows, tf = [], []
    for i, p in enumerate(corpus):
        r = {"id": f"c{i}", "document_id": f"d{i}", "title": p["title"], "section": "", "text": p["text"],
             "startup": None, "doc_date": None}
        r["phrases"] = retrieval.phrases_of(f"{r['section']}\n{r['text']}")
        rows.append(r)
        tf.append(Counter(retrieval.tokenize(f"{r['title']} {r['section']} {r['text']}")))
    df: Counter = Counter()
    for c in tf:
        df.update(c.keys())
    avgdl = sum(sum(c.values()) for c in tf) / len(tf)
    vecs = np.array(emb.embed([f"{r['title']} · {r['section']}\n{r['text']}" for r in rows]), dtype=np.float64)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12

    keys: Dict[str, int] = {}
    p2c: Dict[int, set] = {}
    c_ph = []
    for ci, r in enumerate(rows):
        ids = []
        for ph in r["phrases"]:
            k = ph.lower()
            keys.setdefault(k, len(keys))
            p2c.setdefault(keys[k], set()).add(ci)
            ids.append(keys[k])
        c_ph.append(sorted(set(ids)))
    P, C = len(keys), len(rows)
    ri, ci_, val = [], [], []
    for pi, cs in p2c.items():  # mention edges, weight 1, both ways
        for c in cs:
            ri += [pi, P + c]; ci_ += [P + c, pi]; val += [1.0, 1.0]
    for ids in c_ph:  # co-mention edges, +0.5 per shared passage, both ways
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                ri += [ids[a], ids[b]]; ci_ += [ids[b], ids[a]]; val += [0.5, 0.5]
    A = sparse.coo_matrix((val, (ri, ci_)), shape=(P + C, P + C)).tocsr()  # duplicates are summed, like +=
    if dense_graph:
        A = A.toarray()
    idx = retrieval.Index([r["id"] for r in rows], rows, tf, df, avgdl, vecs, emb.signature, list(keys), p2c, A, C)
    # inverted index for the fast BM25
    post = defaultdict(lambda: ([], []))
    for i, c in enumerate(tf):
        for t, f in c.items():
            post[t][0].append(i); post[t][1].append(f)
    idx._post = {t: (np.array(a), np.array(b, dtype=np.float64)) for t, (a, b) in post.items()}
    idx._dl = np.array([sum(c.values()) for c in tf], dtype=np.float64)
    return idx


# ---- drop-in equivalents ----------------------------------------------------------

def fast_bm25(idx, terms, k1: float = 1.2, b: float = 0.75):
    n = len(idx.tf)
    scores = np.zeros(n)
    for t, w in terms.items():
        df = idx.df.get(t, 0)
        if not df:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        docs, f = idx._post[t]
        dl = idx._dl[docs]
        scores[docs] += w * idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / idx.avgdl))
    return scores


def sparse_ppr(A, reset, damping: float = 0.5, iters: int = 60):
    n = A.shape[0]
    if n == 0 or reset.sum() <= 0:
        return np.zeros(n)
    r = reset / reset.sum()
    deg = np.asarray(A.sum(axis=1)).ravel()
    inv = np.divide(1.0, deg, out=np.zeros_like(deg), where=deg > 0)
    At = A.T.tocsr() if sparse.issparse(A) else A.T
    p = r.copy()
    for _ in range(iters):
        nxt = (1 - damping) * r + damping * (At @ (p * inv)) + damping * p[deg == 0].sum() * r
        if np.abs(nxt - p).sum() < 1e-9:
            return nxt
        p = nxt
    return p


def plain_bm25(idx, query: str, k: int) -> List[int]:
    s = fast_bm25(idx, {t: 1.0 for t in retrieval.content_terms(query)})
    order = np.argsort(-s)
    return [int(i) for i in order[:k] if s[i] > 0]


# ---- runs -----------------------------------------------------------------------

def echo_search(idx, query: str, k: int, baseline: bool = False) -> List[int]:
    retrieval.build_index = lambda scope: idx
    res = retrieval.search(None, query, top_k=k, baseline=baseline)
    return [int(h.chunk_id[1:]) for h in res.hits]


def check_equivalence(data_dir: str) -> None:
    """Original functions vs the drop-ins on a 400-passage MuSiQue slice: same scores, same top 5."""
    qs, corpus = load(data_dir, "musique", 25)
    keep = {(p["title"], p["paragraph_text"]) for q in qs for p in q["paragraphs"]}
    small = [p for p in corpus if (p["title"], p["text"]) in keep][:400]
    idx = build(small, dense_graph=True)
    worst, same = 0.0, 0
    for q in qs:
        terms = {t: 1.0 for t in retrieval.content_terms(q["question"])}
        worst = max(worst, float(np.abs(ORIG_BM25(idx, terms) - fast_bm25(idx, terms)).max()))
        retrieval.run_ppr, retrieval.bm25 = ORIG_PPR, ORIG_BM25
        a = echo_search(idx, q["question"], 5)
        retrieval.run_ppr, retrieval.bm25 = sparse_ppr, fast_bm25
        idx_s = idx
        idx_s.adjacency = sparse.csr_matrix(idx.adjacency)
        b = echo_search(idx_s, q["question"], 5)
        idx.adjacency = idx_s.adjacency.toarray()
        same += a == b
    print(f"equivalence: BM25 max abs diff {worst:.2e}; identical Echo top-5 for {same}/{len(qs)} questions")
    if same != len(qs) or worst > 1e-9:
        raise SystemExit("the drop-in functions are not equivalent; refusing to report numbers")


def recall(ranked: List[int], gold: set, k: int) -> float:
    return len(set(ranked[:k]) & gold) / len(gold) if gold else 0.0


def run(data_dir: str, name: str, limit: int) -> Dict:
    qs, corpus = load(data_dir, name, limit)
    text_id = {p["title"] + "\n" + p["text"]: i for i, p in enumerate(corpus)}
    t0 = time.time()
    idx = build(corpus)
    build_s = time.time() - t0
    systems = {"bm25": lambda q: plain_bm25(idx, q, 5),
               "echo_vector_only": lambda q: echo_search(idx, q, 5, baseline=True),
               "echo_hybrid": lambda q: echo_search(idx, q, 5)}
    out = {"dataset": name, "questions": len(qs), "passages": len(corpus), "index_build_s": round(build_s, 1),
           "phrase_nodes": len(idx.phrase_keys), "graph_edges": int(idx.adjacency.nnz), "systems": {}}
    missing = 0
    golds = []
    for q in qs:
        g = {text_id[t] for t in gold_passages(q, name) if t in text_id}
        missing += len(gold_passages(q, name)) - len(g)
        golds.append(g)
    out["gold_passages_not_in_corpus"] = missing
    for sysname, fn in systems.items():
        r2, r5, t = [], [], time.time()
        for q, g in zip(qs, golds):
            ranked = fn(q["question"])
            r2.append(recall(ranked, g, 2)); r5.append(recall(ranked, g, 5))
        out["systems"][sysname] = {"recall@2": round(100 * float(np.mean(r2)), 1),
                                   "recall@5": round(100 * float(np.mean(r5)), 1),
                                   "ms_per_query": round(1000 * (time.time() - t) / len(qs), 1)}
        print(name, sysname, out["systems"][sysname], flush=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--limit", type=int, default=0, help="questions per dataset (0 = all 1,000)")
    ap.add_argument("--datasets", default=",".join(DATASETS))
    a = ap.parse_args()
    check_equivalence(a.data)
    retrieval.run_ppr, retrieval.bm25 = sparse_ppr, fast_bm25
    results = [run(a.data, n, a.limit) for n in a.datasets.split(",")]
    report = {"metric": "passage recall@k (%), HippoRAG 2 protocol", "embedder": Embedder().signature,
              "model_keys": "none", "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
              "results": results}
    print(json.dumps(report, indent=1))
    if a.out:
        json.dump(report, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
