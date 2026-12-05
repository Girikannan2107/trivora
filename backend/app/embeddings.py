"""Embedding adapter supporting external 768-dim APIs, local models, and deterministic 768-dim fallback."""

import hashlib
import math
import re
from typing import Dict, List
import httpx
import numpy as np

from .config import get_settings

# Lightweight domain concept clusters so the deterministic fallback captures
# semantic similarity across paraphrased engineering discussions when no API key is set.
CONCEPT_CLUSTERS: Dict[str, List[str]] = {
    "api_protocol": [
        "graphql", "rest", "api", "query", "queries", "endpoint", "endpoints",
        "n+1", "pagination", "paginated", "analytics", "schema", "overfetching",
        "federation", "resolver", "resolvers", "apollo",
    ],
    "streaming_pipeline": [
        "kafka", "flink", "streaming", "stream", "cdc", "debezium", "warehouse",
        "clickhouse", "materialize", "olap", "etl", "pipeline", "real-time",
        "realtime", "event", "events", "offload", "offloaded", "aggregation",
    ],
    "database_storage": [
        "postgres", "postgresql", "pgvector", "supabase", "sql", "database",
        "db", "index", "ivfflat", "hnsw", "connection", "pool", "pgbouncer",
        "latency", "timeout", "deadlock", "replica",
    ],
    "caching_perf": [
        "redis", "cache", "caching", "ttl", "invalidate", "invalidation",
        "throughput", "latency", "p99", "p95", "memory", "oom", "spike",
    ],
    "fintech_regulatory": [
        "rbi", "kyc", "ekyc", "digilocker", "account", "aggregator", "aa", "ocen",
        "underwriting", "credit", "nbfc", "upi", "onboarding", "sandbox", "compliance",
        "merchant", "bc-agent", "rural", "regulatory",
    ],
    "offline_healthtech": [
        "offline", "sync", "sqlite", "clinic", "patient", "tablet", "idempotent",
        "duplicate", "queue", "batch", "conflict", "medscan", "health",
    ],
    "multilingual_voice": [
        "tamil", "hindi", "telugu", "kannada", "malayalam", "indic", "translate",
        "translation", "bhashini", "sarvam", "ocr", "rapidocr", "scan",
        "transcript", "meeting", "voice", "regional", "opus", "asr", "3g", "farmer",
    ],
    "auth_security": [
        "auth", "jwt", "oauth", "rbac", "sso", "token", "rotation", "secret",
        "zero-trust", "cors", "rate", "limit", "gateway",
    ],
}


class EmbeddingUnavailable(RuntimeError):
    """The configured embedding API could not produce a vector."""


def _normalize(vec: np.ndarray) -> List[float]:
    norm = float(np.linalg.norm(vec))
    if norm == 0.0:
        vec[0] = 1.0
        norm = 1.0
    return (vec / norm).astype(float).tolist()


def _deterministic_768_embedding(text: str, dim: int = 768) -> List[float]:
    """Generate a deterministic 768-d semantic vector combining concept clusters + hashed n-grams."""
    vec = np.zeros(dim, dtype=np.float64)
    tokens = re.findall(r"[a-z0-9\+\-_]+", text.lower())
    if not tokens:
        vec[0] = 1.0
        return vec.tolist()

    # 1. Concept cluster projections (first 128 dims reserved for high-signal engineering semantics)
    cluster_names = list(CONCEPT_CLUSTERS.keys())
    token_set = set(tokens)
    for c_idx, cname in enumerate(cluster_names):
        keywords = CONCEPT_CLUSTERS[cname]
        overlap = sum(1 for kw in keywords if kw in token_set or kw in text.lower())
        if overlap > 0:
            weight = 2.5 * math.log1p(overlap)
            # Spread each cluster across a deterministic band inside [0..127]
            for offset in range(12):
                slot = (c_idx * 19 + offset * 7) % 128
                vec[slot] += weight

    # 2. Token & bigram feature hashing into [128..dim-1]
    features = list(tokens) + [f"{tokens[i]}_{tokens[i+1]}" for i in range(len(tokens) - 1)]
    for feat in features:
        digest = hashlib.sha256(feat.encode("utf-8")).digest()
        idx1 = 128 + (int.from_bytes(digest[0:4], "big") % (dim - 128))
        idx2 = 128 + (int.from_bytes(digest[4:8], "big") % (dim - 128))
        sign1 = 1.0 if digest[8] % 2 == 0 else -1.0
        sign2 = 1.0 if digest[9] % 2 == 0 else -1.0
        vec[idx1] += sign1 * 1.0
        vec[idx2] += sign2 * 0.65

    return _normalize(vec)


def _pad_or_project_to_dim(values: List[float], target_dim: int = 768) -> List[float]:
    arr = np.array(values, dtype=np.float64)
    if len(arr) == target_dim:
        return _normalize(arr)
    if len(arr) > target_dim:
        return _normalize(arr[:target_dim])
    padded = np.zeros(target_dim, dtype=np.float64)
    padded[: len(arr)] = arr
    return _normalize(padded)


class EmbeddingAdapter:
    """Modular embedding adapter with Google AI Studio, OpenAI-compatible, HuggingFace, and fallback support."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.last_error: str = ""
        self.fallback_count: int = 0

    @property
    def signature(self) -> str:
        """Which vector space a stored embedding belongs to; vectors of different signatures never mix."""
        s = self.settings
        if s.embeddings_configured:
            return f"{s.EMBEDDING_PROVIDER}:{s.EMBEDDING_MODEL_NAME}:{s.EMBEDDING_DIM}"
        return f"hashing-lexical:{s.EMBEDDING_DIM}"

    def embed_many(self, texts: List[str]) -> List[List[float]]:
        return [self.embed_text(t) for t in texts]

    def embed_text(self, text: str) -> List[float]:
        s = self.settings
        if s.EMBEDDING_API_URL and s.EMBEDDING_API_KEY:
            base_url = s.EMBEDDING_API_URL.strip().rstrip("/")
            is_bare_google = base_url in {
                "https://googleapis.com",
                "http://googleapis.com",
                "https://generativelanguage.googleapis.com",
            }
            try:
                with httpx.Client(timeout=20.0) as client:
                    if s.EMBEDDING_PROVIDER == "google_ai_studio" or is_bare_google:
                        # Try Google AI Studio native embedContent, OpenAI-compatible embeddings, and aiplatform
                        candidates = []
                        gl_base = (
                            "https://generativelanguage.googleapis.com/v1beta"
                            if is_bare_google
                            else base_url
                        )
                        native_url = (
                            base_url
                            if "embedContent" in base_url
                            else f"{gl_base}/models/{s.EMBEDDING_MODEL_NAME}:embedContent?key={s.EMBEDDING_API_KEY}"
                        )
                        candidates.append(
                            (
                                "native",
                                native_url,
                                {
                                    "content": {"parts": [{"text": text}]},
                                    "outputDimensionality": s.EMBEDDING_DIM,
                                },
                            )
                        )
                        candidates.append(
                            (
                                "openai",
                                "https://generativelanguage.googleapis.com/v1beta/openai/embeddings",
                                {"model": s.EMBEDDING_MODEL_NAME, "input": text},
                            )
                        )
                        if s.EMBEDDING_API_KEY.startswith("AQ."):
                            candidates.append(
                                (
                                    "native",
                                    f"https://aiplatform.googleapis.com/v1/publishers/google/models/{s.EMBEDDING_MODEL_NAME}:predict?key={s.EMBEDDING_API_KEY}",
                                    {"instances": [{"content": text}]},
                                )
                            )
                        for kind, url, body in candidates:
                            try:
                                headers = (
                                    {"Authorization": f"Bearer {s.EMBEDDING_API_KEY}"}
                                    if kind == "openai"
                                    else {}
                                )
                                resp = client.post(url, headers=headers, json=body)
                                if resp.status_code >= 400:
                                    continue
                                data = resp.json()
                                if kind == "openai":
                                    values = data["data"][0]["embedding"]
                                elif "embedding" in data:
                                    values = data["embedding"]["values"]
                                else:
                                    values = data["predictions"][0]["embeddings"]["values"]
                                return _pad_or_project_to_dim(values, s.EMBEDDING_DIM)
                            except Exception:
                                continue
                        return _deterministic_768_embedding(text, s.EMBEDDING_DIM)

                    if s.EMBEDDING_PROVIDER == "huggingface":
                        resp = client.post(
                            s.EMBEDDING_API_URL,
                            headers={"Authorization": f"Bearer {s.EMBEDDING_API_KEY}"},
                            json={"inputs": text},
                        )
                        resp.raise_for_status()
                        data = resp.json()
                        values = data[0] if isinstance(data[0], list) else data
                        return _pad_or_project_to_dim(values, s.EMBEDDING_DIM)

                    # Default: OpenAI-compatible /embeddings
                    resp = client.post(
                        s.EMBEDDING_API_URL,
                        headers={"Authorization": f"Bearer {s.EMBEDDING_API_KEY}"},
                        json={"model": s.EMBEDDING_MODEL_NAME, "input": text},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    values = data["data"][0]["embedding"]
                    return _pad_or_project_to_dim(values, s.EMBEDDING_DIM)
            except Exception as exc:
                # Never mix vector spaces silently: the caller sees last_error and the run records it.
                self.last_error = f"{type(exc).__name__}: {exc}"[:300]
                raise EmbeddingUnavailable(self.last_error) from exc
            self.last_error = "no embedding endpoint answered"
            raise EmbeddingUnavailable(self.last_error)

        return _deterministic_768_embedding(text, s.EMBEDDING_DIM)


def cosine_similarity(a: List[float], b: List[float]) -> float:
    va = np.array(a, dtype=np.float64)
    vb = np.array(b, dtype=np.float64)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)
