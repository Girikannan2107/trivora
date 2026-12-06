"""Hybrid retrieval over chunks: keyword (BM25) + vector + graph (HippoRAG-style PPR), fused with RRF.

Everything starts from the caller's access scope: the index is built from the chunks that scope may
read (``access.chunks``), so hidden text never enters scoring, graph expansion or a prompt.

* **Keyword** — BM25 (k1 = 1.2, b = 0.75) with the query expanded through the hub concept groups,
  so "readings disappear before dawn" also hits "telemetry dropouts … browned out".
* **Vector** — cosine similarity between the query vector and chunk vectors of the same signature.
* **Graph** — HippoRAG 2 style: phrase nodes (technologies, partners, concepts) and passage nodes
  (chunks); mention, co-mention and evolution edges (confirmed supersedes / solves / revived links);
  Personalized PageRank (damping 0.5) seeded from the query's linked phrases (each divided by the
  number of passages that mention it) plus 0.05 × min-max dense scores on passages.
* **Fusion** — reciprocal rank fusion (k = 60) of the three rankings, then a light re-ranker
  (query-term coverage). ``baseline=True`` returns plain vector ranking for the evaluation.
"""

from __future__ import annotations

import math
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from . import access, db
from .concepts import CONCEPTS, concept_tokens, concepts_in, expansion_terms, label
from .embeddings import Embedder, EmbeddingUnavailable
from .governance import log

STOP = set("""a an the and or but if of to in on at by for with from into onto over under about after before
between during is are was were be been being am do does did done have has had having this that these those it its
they them their there here we our us you your he she his her i me my what which who whom whose when where why how
not no nor so than then too very can could should would will shall may might must also just only any all some
each every more most other such own same both few new now up down out off again once further while because as
until per via one two three get got let make made say said says use used using want need like still yet even
did ever anyone anything someone something hub startup startups team""".split())

PHRASE_PATTERNS = [
    r"\b(?:LoRa(?:WAN)?|GSM|NB-IoT|4G|2G|Wi-Fi|Bluetooth|UPI|NBFC|KYC|RBI|PHCs?|FPOs?|TB|EV|ML|API)\b",
    r"\b[A-Z][a-z]+[A-Z][A-Za-z]+\b",  # CamelCase names (VitalLink, PayKirana, CrediLink)
    r"\b(?:Dr\.\s)?[A-Z][a-z]+\s[A-Z][a-z]+\b",  # two capitalised words (people, places, programmes)
]


def tokenize(text: str) -> List[str]:
    toks = re.findall(r"[a-z0-9][a-z0-9\-]*", text.lower())
    out = []
    expanded = []
    for t in toks:
        expanded.append(t)
        if "-" in t:
            expanded.extend(p for p in t.split("-") if p)
    for t in expanded:
        if t in STOP or len(t) < 2:
            continue
        if len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
        out.append(t)
    return out


def content_terms(text: str) -> List[str]:
    return list(dict.fromkeys(tokenize(text)))


def phrases_of(text: str) -> List[str]:
    found: Dict[str, str] = {}
    for pat in PHRASE_PATTERNS:
        for m in re.finditer(pat, text):
            ph = m.group(0).strip()
            first = ph.split()[0].lower()
            if first in STOP or ph.lower() in ("sample data",):
                continue
            found.setdefault(ph.lower().rstrip("s") if len(ph) > 4 else ph.lower(), ph)
    for c in concept_tokens(text):
        found[f"concept:{c}"] = f"concept:{c}"
    return list(found.values())[:40]


# ---- index -----------------------------------------------------------------

@dataclass
class Index:
    chunk_ids: List[str]
    rows: List[Dict]
    tf: List[Counter]
    df: Counter
    avgdl: float
    vectors: Optional[np.ndarray]
    signature: str
    phrase_keys: List[str]
    p2c: Dict[int, Set[int]]
    adjacency: np.ndarray
    vector_chunks: int = 0  # chunks with a vector of the current encoder
    built_at: float = field(default_factory=time.time)

    def stats(self) -> Dict[str, int]:
        return {"chunks": len(self.chunk_ids), "phrase_nodes": len(self.phrase_keys),
                "mention_edges": int(sum(len(v) for v in self.p2c.values())), "vector_chunks": self.vector_chunks}


_cache: Dict[str, Tuple[Tuple, Index]] = {}
_lock = threading.Lock()


def _data_version() -> Tuple:
    # one round trip: every part is a scalar sub-query of a single SELECT
    sq = lambda stmt: stmt.scalar_subquery()  # noqa: E731
    r = db.one(db.select(sq(db.select(db.func.count()).select_from(db.chunks)).label("c"),
                         sq(db.select(db.func.count()).select_from(db.edges)).label("e"),
                         sq(db.select(db.func.count()).select_from(db.documents)).label("d"),
                         sq(db.select(db.func.max(db.revisions.c.at))).label("r"),
                         sq(db.select(db.func.max(db.documents.c.created_at))).label("t"),
                         # a visibility change alters no count, so key on its audit entry: every instance sees it
                         sq(db.select(db.func.max(db.audit.c.seq)).where(
                             db.audit.c.action == "document.visibility")).label("v")))
    return (int(r["c"] or 0), int(r["e"] or 0), int(r["d"] or 0), r["r"], r["t"], int(r["v"] or 0),
            Embedder().signature)


def build_index(scope: access.Scope) -> Index:
    version = _data_version()
    with _lock:
        hit = _cache.get(scope.key)
        if hit and hit[0] == version:
            return hit[1]

    rows = _join_docs(access.chunks(scope))
    tf = [Counter(tokenize(f"{r.get('title', '')} {r['section']} {r['text']}")) for r in rows]
    df: Counter = Counter()
    for c in tf:
        df.update(c.keys())
    avgdl = (sum(sum(c.values()) for c in tf) / len(tf)) if tf else 1.0

    signature = Embedder().signature
    vecs = None
    has_vec = np.array([bool(r.get("embedding")) and r.get("embed_signature") == signature for r in rows], dtype=bool)
    if rows and has_vec.any():
        # chunks embedded with another encoder (an API failure, or a switch before re-indexing) get a zero
        # vector: they still rank by keyword and graph, and one stale chunk no longer turns vectors off
        dim = len(next(r["embedding"] for r, ok in zip(rows, has_vec) if ok))
        vecs = np.zeros((len(rows), dim), dtype=np.float64)
        for i, r in enumerate(rows):
            if has_vec[i] and len(r["embedding"]) == dim:
                vecs[i] = r["embedding"]
            else:
                has_vec[i] = False
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-12

    # graph: phrase nodes + chunk nodes
    keys: Dict[str, int] = {}
    p2c: Dict[int, Set[int]] = {}
    c_ph: List[List[int]] = []
    for ci, r in enumerate(rows):
        ids = []
        for ph in (r.get("phrases") or []):
            k = ph.lower()
            if k not in keys:
                keys[k] = len(keys)
            p2c.setdefault(keys[k], set()).add(ci)
            ids.append(keys[k])
        c_ph.append(sorted(set(ids)))
    P, C = len(keys), len(rows)
    A = np.zeros((P + C, P + C))
    for pi, cs in p2c.items():
        for ci in cs:
            A[pi, P + ci] = A[P + ci, pi] = 1.0
    for ids in c_ph:
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                A[ids[a], ids[b]] += 0.5
                A[ids[b], ids[a]] += 0.5
    # evolution edges between the chunks that carry the linked memories
    cid_index = {r["id"]: i for i, r in enumerate(rows)}
    mem_chunk = {m["id"]: m["chunk_id"] for m in db.rows(db.select(db.memories.c.id, db.memories.c.chunk_id))}
    for e in access.edges(scope):
        a, b = cid_index.get(mem_chunk.get(e["source_id"], "")), cid_index.get(mem_chunk.get(e["target_id"], ""))
        if a is not None and b is not None and a != b:
            A[P + a, P + b] = A[P + b, P + a] = 1.0

    idx = Index([r["id"] for r in rows], rows, tf, df, avgdl, vecs, signature, list(keys), p2c, A,
                int(has_vec.sum()) if rows else 0)
    with _lock:
        _cache[scope.key] = (version, idx)
    return idx


def _join_docs(rows: List[Dict]) -> List[Dict]:
    ids = list({r["document_id"] for r in rows})
    docs = {d["id"]: d for d in db.rows(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.startup,
                                                  db.documents.c.doc_date, db.documents.c.visibility,
                                                  db.documents.c.author, db.documents.c.source_type)
                                         .where(db.documents.c.id.in_(ids)))}
    out = []
    for r in rows:
        d = docs.get(r["document_id"], {})
        out.append({**r, **{k: v for k, v in d.items() if k != "id"}})
    return out


def invalidate() -> None:
    with _lock:
        _cache.clear()


# ---- scoring ---------------------------------------------------------------

def bm25(idx: Index, terms: Dict[str, float], k1: float = 1.2, b: float = 0.75) -> np.ndarray:
    n = len(idx.tf)
    scores = np.zeros(n)
    for t, w in terms.items():
        df = idx.df.get(t, 0)
        if not df:
            continue
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        for i, c in enumerate(idx.tf):
            f = c.get(t, 0)
            if f:
                dl = sum(c.values())
                scores[i] += w * idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / idx.avgdl))
    return scores


def run_ppr(A: np.ndarray, reset: np.ndarray, damping: float = 0.5, iters: int = 60) -> np.ndarray:
    n = A.shape[0]
    if n == 0 or reset.sum() <= 0:
        return np.zeros(n)
    r = reset / reset.sum()
    deg = A.sum(axis=1)
    T = np.divide(A, deg[:, None], out=np.zeros_like(A), where=deg[:, None] > 0)
    p = r.copy()
    for _ in range(iters):
        nxt = (1 - damping) * r + damping * (T.T @ p) + damping * p[deg == 0].sum() * r
        if np.abs(nxt - p).sum() < 1e-9:
            return nxt
        p = nxt
    return p


def _minmax(x: np.ndarray) -> np.ndarray:
    if x.size == 0:
        return x
    lo, hi = float(x.min()), float(x.max())
    return (x - lo) / (hi - lo) if hi - lo > 1e-12 else (np.ones_like(x) if hi > 0 else np.zeros_like(x))


def _rank(scores: np.ndarray, keep: np.ndarray) -> List[int]:
    order = [int(i) for i in np.argsort(-scores) if keep[i] and scores[i] > 0]
    return order


@dataclass
class Hit:
    chunk_id: str
    score: float
    keyword: float
    dense: float
    graph: float
    coverage: float
    row: Dict

    def public(self) -> Dict:
        r = self.row
        return {"chunk_id": self.chunk_id, "document_id": r["document_id"], "title": r.get("title", ""),
                "section": r.get("section", ""), "page": r.get("page"), "startup": r.get("startup"),
                "date": r.get("doc_date"), "visibility": r.get("visibility"), "text": r["text"],
                "score": round(self.score, 4), "signals": {"keyword": round(self.keyword, 3),
                                                          "vector": round(self.dense, 3),
                                                          "graph": round(self.graph, 3),
                                                          "coverage": round(self.coverage, 3)}}


@dataclass
class Result:
    hits: List[Hit]
    mode: str
    linked_phrases: List[str]
    expanded_concepts: List[str]
    stats: Dict[str, int]
    query_terms: List[str]
    latency_ms: int = 0


def search(scope: access.Scope, query: str, top_k: int = 8, baseline: bool = False,
           exclude_startup: Optional[str] = None, only_startups: Optional[Sequence[str]] = None,
           exclude_docs: Sequence[str] = (), before: Optional[str] = None, settings: Optional[Dict] = None) -> Result:
    t0 = time.time()
    s = settings or {}
    damping = float(s.get("ppr_damping", 0.5))
    pnw = float(s.get("passage_node_weight", 0.05))
    idx = build_index(scope)
    n = len(idx.rows)
    q_terms = content_terms(query)
    if n == 0:
        return Result([], "empty", [], [], idx.stats(), q_terms)

    keep = np.ones(n, dtype=bool)
    for i, r in enumerate(idx.rows):
        if exclude_startup and r.get("startup") == exclude_startup:
            keep[i] = False
        if only_startups is not None and r.get("startup") not in only_startups:
            keep[i] = False
        if r["document_id"] in exclude_docs:
            keep[i] = False
        if before and r.get("doc_date") and r["doc_date"] > before:
            keep[i] = False

    embedder = Embedder()
    dense = np.zeros(n)
    dense_used, dense_note = False, "no chunk vectors of the current encoder"
    if idx.vectors is not None:
        try:
            qv = np.array(embedder.embed_one(query, query=True))
            qv /= np.linalg.norm(qv) + 1e-12
            dense, dense_used = idx.vectors @ qv, True
        except EmbeddingUnavailable as exc:  # keyword + graph still answer; the mode says vectors were off
            dense_note = f"query embedding failed ({exc})"
            log("WARN", "retrieval", f"vector search skipped: {exc}"[:300])

    if baseline:
        order = _rank(np.clip(dense, 1e-9, None) * keep, keep)[:top_k]
        hits = [Hit(idx.chunk_ids[i], float(dense[i]), 0.0, float(dense[i]), 0.0, _coverage(q_terms, idx.tf[i]),
                    idx.rows[i]) for i in order]
        return Result(hits, "vector-only baseline" if dense_used else f"vector-only baseline unavailable: {dense_note}",
                      [], [], idx.stats(), q_terms, int((time.time() - t0) * 1000))

    # keyword with concept expansion
    q_concepts = concept_tokens(query)
    weights: Dict[str, float] = {t: 1.0 for t in q_terms}
    for term in expansion_terms(q_concepts):
        for t in tokenize(term):
            weights.setdefault(t, 0.35)
    kw = bm25(idx, weights)

    # graph: link query to phrase nodes
    P = len(idx.phrase_keys)
    link = np.zeros(P)
    q_phr = {p.lower() for p in phrases_of(query)}
    qlow = query.lower()
    for i, key in enumerate(idx.phrase_keys):
        if key in q_phr or (not key.startswith("concept:") and len(key) >= 3 and
                            re.search(rf"(?<![a-z0-9]){re.escape(key)}", qlow)):
            link[i] = 1.0
    top = np.argsort(-link)[: max(1, int(s.get("linking_top_k", 5)) + len(q_concepts))]
    phrase_w = np.zeros(P)
    linked = []
    for i in top:
        if link[i] > 0:
            phrase_w[i] = link[i] / max(len(idx.p2c.get(int(i), ())), 1)
            linked.append(idx.phrase_keys[int(i)])
    reset = np.concatenate([phrase_w, _minmax(np.clip(dense, 0, None)) * pnw])
    reset[P:] *= keep
    graph = run_ppr(idx.adjacency, reset, damping)[P:] if reset.sum() > 0 else np.zeros(n)

    fused = np.zeros(n)
    for scores in ((kw, dense, graph) if dense_used else (kw, graph)):
        for rank, i in enumerate(_rank(scores, keep)):
            fused[i] += 1.0 / (60 + rank + 1)
    cov_q = np.array([_coverage(q_terms, c) for c in idx.tf])
    cov_x = np.array([_coverage(list(weights), c, weights) for c in idx.tf])
    final = fused * (0.4 + cov_q + 0.3 * cov_x)
    order = _rank(final, keep)[:top_k]
    hits = [Hit(idx.chunk_ids[i], float(final[i]), float(_minmax(kw)[i]), float(dense[i]),
                float(_minmax(graph)[i]), float(_coverage(q_terms, idx.tf[i])), idx.rows[i]) for i in order]
    mode = "hybrid: keyword + vector + graph" if dense_used else f"hybrid: keyword + graph ({dense_note})"
    return Result(hits, mode, [x for x in linked if not x.startswith("concept:")],
                  [label(c) for c in sorted(q_concepts)], idx.stats(), q_terms, int((time.time() - t0) * 1000))


def _coverage(terms: List[str], tf: Counter, weights: Optional[Dict[str, float]] = None) -> float:
    if not terms:
        return 0.0
    if weights:
        total = sum(weights.values())
        return sum(w for t, w in weights.items() if tf.get(t)) / total if total else 0.0
    return sum(1 for t in terms if tf.get(t)) / len(terms)


def concept_profile(text: str) -> Dict[str, List[str]]:
    return concepts_in(text)


__all__ = ["search", "build_index", "invalidate", "phrases_of", "tokenize", "content_terms", "Result", "Hit",
           "CONCEPTS"]
