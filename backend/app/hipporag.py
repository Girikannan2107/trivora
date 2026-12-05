"""HippoRAG-2 style retrieval over the institutional memory graph.

Follows OSU-NLP-Group/HippoRAG (``graph_search_with_fact_entities`` / ``run_ppr``), sized
for a hub's memory store and with no heavy dependencies:

* **Nodes** – *phrase* nodes (systems, regulators, schemes, metrics, people… mentioned in
  memories) and *passage* nodes (one per memory unit).
* **Edges** – passage↔phrase (mention), phrase↔phrase (co-mention in a unit, and
  *synonymy* when two phrases' embeddings or character trigrams are ≥ the synonym
  threshold, HippoRAG's ``synonymy_edge_sim_threshold`` = 0.8) and passage↔passage for
  confirmed evolution edges (SUPERSEDES, INVALIDATES_CONSTRAINT, SOLVES).
* **Query** – link the query to its top-k phrase nodes (``linking_top_k`` = 5); each
  phrase's weight is divided by the number of passages that mention it (HippoRAG's
  specificity normalisation). Passage nodes get min-max normalised dense scores ×
  ``passage_node_weight`` (0.05). Personalized PageRank with ``damping`` 0.5 spreads that
  reset vector through the graph, and passages are ranked by their PPR mass.

When no phrase links, retrieval falls back to dense ranking — HippoRAG does the same.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from . import db
from .embeddings import EmbeddingAdapter, EmbeddingUnavailable

STOP = {
    "the", "and", "for", "with", "that", "this", "from", "into", "because", "when", "what", "have", "has",
    "was", "were", "are", "our", "team", "use", "using", "need", "want", "should", "can", "not", "all", "new",
    "now", "they", "their", "them", "its", "but", "also", "than", "then", "after", "before", "over", "under",
    "decision", "decided", "rejected", "adopted", "startup", "cohort", "mentor", "pod", "will", "would",
    "could", "about", "which", "while", "where", "who", "why", "how", "did", "does", "per", "via",
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
    "november", "december", "mock", "record",
}

# Terms the hub talks about; any found in a memory becomes a phrase node.
CATALOG = [
    "Account Aggregator", "DigiLocker", "OCEN", "UPI", "ONDC", "RBI", "RBI Sandbox", "KYC", "eKYC", "video KYC",
    "NBFC", "BC-agent", "credit underwriting", "digital lending", "co-lending", "UPI Lite", "UPI 123PAY",
    "PostgreSQL", "Supabase", "SQLite", "Kafka", "Redis", "GraphQL", "ClickHouse", "offline sync", "Firebase",
    "Flutter", "React Native", "PWA", "WhatsApp", "IVR", "voice onboarding", "Sarvam", "Bhashini", "ASR",
    "Opus", "OCR", "LLM", "Gemma", "cold storage", "cold chain", "solar", "IoT", "LoRa", "drone", "FPO",
    "mandi", "e-NAM", "ABDM", "ABHA", "telemedicine", "ASHA worker", "clinic", "tablet", "3G", "2G", "4G",
    "pricing", "freemium", "subscription", "commission", "unit economics", "CAC", "LTV", "burn rate",
    "runway", "GMV", "churn", "retention", "conversion", "drop-off", "onboarding", "pilot", "pilot customer",
    "seed round", "angel", "grant", "SISFS", "DPIIT", "GST", "pre-seed", "valuation", "term sheet",
    "B2B", "B2C", "D2C", "SaaS", "marketplace", "field sales", "channel partner", "distributor",
    "p95 latency", "p99 latency", "SLA", "uptime", "data residency", "DPDP Act", "consent",
]
_CATALOG_LOWER = [(c, c.lower()) for c in CATALOG]


def normalize_phrase(p: str) -> str:
    p = p.strip().strip(".,;:()[]\"'").lower()
    p = re.sub(r"\s+", " ", p)
    if len(p) > 4 and p.endswith("s") and not p.endswith("ss"):
        p = p[:-1]
    return p


def extract_phrases(text: str, extra: Sequence[str] = ()) -> List[str]:
    """Phrase nodes in a text: catalog terms, acronyms, capitalised and hyphenated terms."""
    found: Dict[str, str] = {}
    low = text.lower()
    for orig, c in _CATALOG_LOWER:
        if re.search(rf"(?<![a-z0-9]){re.escape(c)}(?![a-z0-9])", low):
            found[normalize_phrase(orig)] = orig
    for m in re.finditer(r"\b[A-Z][A-Z0-9]{1,7}(?:-[A-Z0-9]+)?\b", text):
        tok = m.group(0)
        if tok.lower() not in STOP and not tok.isdigit():
            found.setdefault(normalize_phrase(tok), tok)
    for m in re.finditer(r"\b([A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,3})\b", text):
        ph = m.group(1)
        first = ph.split()[0].lower()
        if first not in STOP:
            found.setdefault(normalize_phrase(ph), ph)
    for m in re.finditer(r"\b[a-z]+(?:-[a-z0-9]+)+\b", text):
        ph = m.group(0)
        if len(ph) >= 6:
            found.setdefault(normalize_phrase(ph), ph)
    for e in extra:
        if e and e.lower() in low:
            found.setdefault(normalize_phrase(e), e)
    return [v for k, v in found.items() if len(k) >= 2][:24]


def _trigrams(s: str) -> Set[str]:
    s = f"  {s} "
    return {s[i:i + 3] for i in range(len(s) - 2)}


def _lexical_sim(a: str, b: str) -> float:
    ta, tb = _trigrams(a), _trigrams(b)
    return len(ta & tb) / max(len(ta | tb), 1)


@dataclass
class MemoryGraph:
    memory_ids: List[str]
    phrase_keys: List[str]
    phrase_labels: List[str]
    phrase_to_memories: Dict[int, Set[int]]
    adjacency: np.ndarray  # symmetric, (P + M) x (P + M); phrases first
    memory_vectors: Optional[np.ndarray]
    phrase_vectors: Optional[np.ndarray]
    synonym_edges: int = 0
    comention_edges: int = 0
    evolution_edges: int = 0
    signature: Tuple = field(default_factory=tuple)

    @property
    def n_phrases(self) -> int:
        return len(self.phrase_keys)

    def stats(self) -> Dict[str, int]:
        return {
            "phrase_nodes": self.n_phrases,
            "passage_nodes": len(self.memory_ids),
            "mention_edges": int(sum(len(v) for v in self.phrase_to_memories.values())),
            "synonym_edges": self.synonym_edges,
            "comention_edges": self.comention_edges,
            "evolution_edges": self.evolution_edges,
        }


_cache: Dict[str, MemoryGraph] = {}
_phrase_vec_cache: Dict[Tuple[str, str], List[float]] = {}
_lock = threading.Lock()


def _graph_signature(synonym_threshold: float) -> Tuple:
    m_count = db.count(db.memories)
    e_count = db.count(db.edges)
    last = db.scalar(db.select(db.func.max(db.memories.c.created_at)))
    return (m_count, e_count, last, round(synonym_threshold, 3), EmbeddingAdapter().signature)


def _embed_phrase(embedder: EmbeddingAdapter, phrase: str) -> Optional[List[float]]:
    key = (embedder.signature, phrase)
    if key not in _phrase_vec_cache:
        try:
            _phrase_vec_cache[key] = embedder.embed_text(phrase)
        except EmbeddingUnavailable:
            return None
    return _phrase_vec_cache[key]


def build_graph(synonym_threshold: float = 0.8, force: bool = False) -> MemoryGraph:
    sig = _graph_signature(synonym_threshold)
    with _lock:
        g = _cache.get("g")
        if g is not None and g.signature == sig and not force:
            return g

    mems = db.rows(db.select(db.memories.c.id, db.memories.c.phrases, db.memories.c.embedding,
                             db.memories.c.embed_signature).order_by(db.memories.c.memory_date))
    edges = db.rows(db.select(db.edges.c.source_memory_id, db.edges.c.target_memory_id, db.edges.c.relation_type))
    embedder = EmbeddingAdapter()
    signature = embedder.signature

    phrase_index: Dict[str, int] = {}
    labels: List[str] = []
    p2m: Dict[int, Set[int]] = {}
    m_phr: List[List[int]] = []
    for mi, m in enumerate(mems):
        ids = []
        for ph in (m.get("phrases") or []):
            key = normalize_phrase(ph)
            if not key:
                continue
            if key not in phrase_index:
                phrase_index[key] = len(labels)
                labels.append(ph)
            pi = phrase_index[key]
            p2m.setdefault(pi, set()).add(mi)
            ids.append(pi)
        m_phr.append(sorted(set(ids)))

    P, M = len(labels), len(mems)
    A = np.zeros((P + M, P + M), dtype=np.float64)
    for pi, ms in p2m.items():
        for mi in ms:
            A[pi, P + mi] = A[P + mi, pi] = 1.0
    comention = 0
    for ids in m_phr:
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                if A[ids[a], ids[b]] == 0:
                    comention += 1
                A[ids[a], ids[b]] += 0.5
                A[ids[b], ids[a]] += 0.5

    keys = list(phrase_index.keys())
    pvecs = None
    vecs = [_embed_phrase(embedder, labels[i]) for i in range(P)]
    if P and all(v is not None for v in vecs):
        pvecs = np.array(vecs, dtype=np.float64)
        pvecs /= np.linalg.norm(pvecs, axis=1, keepdims=True) + 1e-12
    synonyms = 0
    if P > 1:
        semantic = pvecs is not None and embedder.settings.embeddings_configured
        sims = pvecs @ pvecs.T if semantic else np.zeros((P, P))
        for a in range(P):
            for b in range(a + 1, P):
                s = max(float(sims[a, b]), _lexical_sim(keys[a], keys[b]))
                if s >= synonym_threshold:
                    A[a, b] = A[b, a] = max(A[a, b], s)
                    synonyms += 1

    mid_index = {m["id"]: i for i, m in enumerate(mems)}
    evo = 0
    for e in edges:
        a, b = mid_index.get(e["source_memory_id"]), mid_index.get(e["target_memory_id"])
        if a is not None and b is not None and e["relation_type"] != "RELATED_TO":
            A[P + a, P + b] = A[P + b, P + a] = 1.0
            evo += 1

    mvecs = None
    good = [m for m in mems if m.get("embedding") and m.get("embed_signature") == signature]
    if mems and len(good) == len(mems):
        mvecs = np.array([m["embedding"] for m in mems], dtype=np.float64)
        mvecs /= np.linalg.norm(mvecs, axis=1, keepdims=True) + 1e-12

    g = MemoryGraph(
        memory_ids=[m["id"] for m in mems], phrase_keys=keys, phrase_labels=labels, phrase_to_memories=p2m,
        adjacency=A, memory_vectors=mvecs, phrase_vectors=pvecs, synonym_edges=synonyms,
        comention_edges=comention, evolution_edges=evo, signature=sig,
    )
    with _lock:
        _cache["g"] = g
    return g


def run_ppr(adjacency: np.ndarray, reset: np.ndarray, damping: float = 0.5, iters: int = 60) -> np.ndarray:
    """Personalized PageRank by power iteration (igraph's prpack gives the same fixed point)."""
    n = adjacency.shape[0]
    if n == 0 or reset.sum() <= 0:
        return np.zeros(n)
    r = reset / reset.sum()
    deg = adjacency.sum(axis=1)
    T = np.divide(adjacency, deg[:, None], out=np.zeros_like(adjacency), where=deg[:, None] > 0)
    p = r.copy()
    for _ in range(iters):
        nxt = (1 - damping) * r + damping * (T.T @ p)
        dangling = p[deg == 0].sum()
        nxt += damping * dangling * r
        if np.abs(nxt - p).sum() < 1e-9:
            p = nxt
            break
        p = nxt
    return p


def _minmax(x: np.ndarray) -> np.ndarray:
    if x.size == 0:
        return x
    lo, hi = float(x.min()), float(x.max())
    if hi - lo < 1e-12:
        return np.ones_like(x) if hi > 0 else np.zeros_like(x)
    return (x - lo) / (hi - lo)


@dataclass
class RetrievalResult:
    ranked: List[Tuple[str, float]]          # (memory_id, ppr score normalised 0..1)
    dense: Dict[str, float]                  # memory_id -> cosine
    linked_phrases: List[Tuple[str, float]]  # (phrase label, link weight)
    mode: str                                # "hipporag-ppr" | "dense-fallback"
    graph_stats: Dict[str, int]


def retrieve(query: str, top_k: int = 10, damping: float = 0.5, passage_node_weight: float = 0.05,
             linking_top_k: int = 5, synonym_threshold: float = 0.8,
             restrict_to: Optional[Set[str]] = None) -> RetrievalResult:
    g = build_graph(synonym_threshold)
    P, M = g.n_phrases, len(g.memory_ids)
    if M == 0:
        return RetrievalResult([], {}, [], "empty", g.stats())

    embedder = EmbeddingAdapter()
    try:
        qvec = np.array(embedder.embed_text(query), dtype=np.float64)
        qvec /= np.linalg.norm(qvec) + 1e-12
    except EmbeddingUnavailable:
        qvec = None

    dense = np.zeros(M)
    if qvec is not None and g.memory_vectors is not None:
        dense = g.memory_vectors @ qvec

    # 1. Link query → phrase nodes (lexical mention = 1.0, else dense phrase similarity)
    link = np.zeros(P)
    q_keys = {normalize_phrase(p) for p in extract_phrases(query)}
    q_tokens = {t for t in re.findall(r"[a-z0-9\-]{3,}", query.lower()) if t not in STOP}
    for i, key in enumerate(g.phrase_keys):
        if key in q_keys or key in q_tokens or (len(key) >= 4 and re.search(rf"(?<![a-z0-9]){re.escape(key)}", query.lower())):
            link[i] = 1.0
    if qvec is not None and g.phrase_vectors is not None and embedder.settings.embeddings_configured:
        # Dense phrase linking only with a real semantic encoder; the lexical hashing fallback
        # would link phrases that merely share n-gram buckets.
        link = np.maximum(link, np.clip(g.phrase_vectors @ qvec, 0, None) * 0.9)
    linked: List[Tuple[str, float]] = []
    phrase_w = np.zeros(P)
    if P:
        top = np.argsort(-link)[:max(1, linking_top_k)]
        for i in top:
            if link[i] <= 0.25:
                continue
            n_mem = max(len(g.phrase_to_memories.get(int(i), ())), 1)
            phrase_w[i] = link[i] / n_mem
            linked.append((g.phrase_labels[int(i)], round(float(link[i]), 3)))

    passage_w = _minmax(np.clip(dense, 0, None)) * passage_node_weight
    reset = np.concatenate([phrase_w, passage_w])
    if restrict_to is not None:
        mask = np.array([1.0 if mid in restrict_to else 0.0 for mid in g.memory_ids])
        reset[P:] *= mask

    dense_map = {mid: round(float(dense[i]), 4) for i, mid in enumerate(g.memory_ids)}
    if phrase_w.sum() <= 0:
        order = np.argsort(-dense)
        ranked = [(g.memory_ids[i], round(float(_minmax(dense)[i]), 4)) for i in order
                  if restrict_to is None or g.memory_ids[i] in restrict_to][:top_k]
        return RetrievalResult(ranked, dense_map, linked, "dense-fallback", g.stats())

    ppr = run_ppr(g.adjacency, reset, damping=damping)[P:]
    scores = _minmax(ppr)
    order = np.argsort(-ppr)
    ranked = []
    for i in order:
        mid = g.memory_ids[i]
        if restrict_to is not None and mid not in restrict_to:
            continue
        if ppr[i] <= 0:
            break
        ranked.append((mid, round(float(scores[i]), 4)))
        if len(ranked) >= top_k:
            break
    return RetrievalResult(ranked, dense_map, linked, "hipporag-ppr", g.stats())


def graph_snapshot() -> Dict[str, object]:
    """Phrase graph for the Memory Graph page (phrase nodes with their passage links)."""
    g = build_graph()
    return {
        "stats": g.stats(),
        "phrases": [
            {"key": g.phrase_keys[i], "label": g.phrase_labels[i],
             "memory_ids": [g.memory_ids[m] for m in sorted(g.phrase_to_memories.get(i, set()))]}
            for i in range(g.n_phrases)
        ],
    }
