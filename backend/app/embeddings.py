"""The one embedding interface.

Providers
---------
* ``google_ai_studio`` — Gemini ``models/{model}:batchEmbedContents`` (header ``x-goog-api-key``),
  ``embedContentConfig.outputDimensionality`` = ``EMBEDDING_DIM`` and ``taskType``
  ``RETRIEVAL_DOCUMENT`` / ``RETRIEVAL_QUERY``. gemini-embedding-001 vectors below 3072 dimensions are
  not normalised by the API, so they are L2-normalised here.
* ``openai_compatible`` — any ``/embeddings`` endpoint.
* ``hashing`` (no key) — a deterministic lexical encoder: feature-hashed words and bigrams plus the
  hub concept groups. It is honest about being lexical; Echo labels it so everywhere.

Vectors carry a *signature* (provider:model:dim). Vectors of different signatures are never compared;
re-index from Admin → Data after switching.
"""

from __future__ import annotations

import hashlib
import re
from typing import List

import httpx
import numpy as np

from .concepts import concept_tokens
from .config import get_settings

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


class EmbeddingUnavailable(RuntimeError):
    """The configured embedding API could not produce a vector."""


def _normalize(vec: np.ndarray) -> List[float]:
    norm = float(np.linalg.norm(vec))
    if norm == 0.0:
        return vec.astype(float).tolist()
    return (vec / norm).astype(float).tolist()


def hashing_embedding(text: str, dim: int = 768) -> List[float]:
    vec = np.zeros(dim, dtype=np.float64)
    tokens = re.findall(r"[a-z0-9][a-z0-9\-]+", text.lower())
    feats = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])] + [f"concept:{c}" for c in concept_tokens(text)] * 2
    for f in feats:
        d = hashlib.sha256(f.encode()).digest()
        vec[int.from_bytes(d[:4], "big") % dim] += 1.0 if d[4] % 2 == 0 else -1.0
    return _normalize(vec)


class Embedder:
    def __init__(self) -> None:
        self.s = get_settings()
        self.last_error = ""

    @property
    def provider(self) -> str:
        return self.s.EMBEDDING_PROVIDER if self.s.embeddings_configured else "hashing"

    @property
    def signature(self) -> str:
        if self.provider == "hashing":
            return f"hashing-lexical:{self.s.EMBEDDING_DIM}"
        return f"{self.provider}:{self.s.EMBEDDING_MODEL_NAME}:{self.s.EMBEDDING_DIM}"

    @property
    def semantic(self) -> bool:
        return self.provider != "hashing"

    def embed(self, texts: List[str], query: bool = False) -> List[List[float]]:
        if not texts:
            return []
        if self.provider == "hashing":
            return [hashing_embedding(t, self.s.EMBEDDING_DIM) for t in texts]
        try:
            if self.provider == "google_ai_studio":
                return self._gemini(texts, query)
            return self._openai(texts)
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"[:300]
            raise EmbeddingUnavailable(self.last_error) from exc

    def embed_one(self, text: str, query: bool = False) -> List[float]:
        return self.embed([text], query)[0]

    def _gemini(self, texts: List[str], query: bool) -> List[List[float]]:
        s = self.s
        base = s.EMBEDDING_API_URL or GEMINI_BASE
        if "generativelanguage.googleapis.com" in base and "/v1" not in base:
            base = GEMINI_BASE
        model = s.EMBEDDING_MODEL_NAME.removeprefix("models/")
        out: List[List[float]] = []
        with httpx.Client(timeout=40.0) as client:
            for i in range(0, len(texts), 90):  # stay under the 100-request batch limit
                batch = texts[i:i + 90]
                body = {"requests": [{
                    "model": f"models/{model}",
                    "content": {"parts": [{"text": t[:8000]}]},
                    "embedContentConfig": {"taskType": "RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
                                           "outputDimensionality": s.EMBEDDING_DIM},
                } for t in batch]}
                r = client.post(f"{base}/models/{model}:batchEmbedContents",
                                headers={"x-goog-api-key": s.EMBEDDING_API_KEY, "Content-Type": "application/json"},
                                json=body)
                r.raise_for_status()
                for e in r.json()["embeddings"]:
                    out.append(_normalize(np.array(e["values"][: s.EMBEDDING_DIM], dtype=np.float64)))
        return out

    def _openai(self, texts: List[str]) -> List[List[float]]:
        s = self.s
        url = s.EMBEDDING_API_URL if s.EMBEDDING_API_URL.endswith("/embeddings") else s.EMBEDDING_API_URL + "/embeddings"
        with httpx.Client(timeout=40.0) as client:
            r = client.post(url, headers={"Authorization": f"Bearer {s.EMBEDDING_API_KEY}"},
                            json={"model": s.EMBEDDING_MODEL_NAME, "input": texts, "dimensions": s.EMBEDDING_DIM})
            r.raise_for_status()
            data = sorted(r.json()["data"], key=lambda d: d.get("index", 0))
        return [_normalize(np.array(d["embedding"][: s.EMBEDDING_DIM], dtype=np.float64)) for d in data]


def cosine(a: List[float], b: List[float]) -> float:
    va, vb = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    d = float(np.linalg.norm(va) * np.linalg.norm(vb))
    return float(va @ vb / d) if d else 0.0
