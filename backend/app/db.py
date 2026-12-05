"""Supabase (PostgreSQL + pgvector) database adapter with seamless in-memory fallback."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .config import get_settings
from .embeddings import cosine_similarity
from .models import DocumentRecord, EdgeRecord, MemoryRecord, MemoryStatus


class MemoryStore:
    """Repository backed by Supabase (PostgreSQL + pgvector) or an in-memory store when unconfigured."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._supabase_client: Any = None
        self._use_supabase = False
        self.supabase_warning: Optional[str] = None

        if self.settings.SUPABASE_URL and self.settings.SUPABASE_SERVICE_KEY:
            try:
                from supabase import create_client

                client = create_client(
                    self.settings.SUPABASE_URL,
                    self.settings.SUPABASE_SERVICE_KEY,
                )
                # Verify schema.sql tables exist before enabling live mode
                client.table("documents").select("id").limit(1).execute()
                self._supabase_client = client
                self._use_supabase = True
            except Exception as exc:
                self._use_supabase = False
                self.supabase_warning = (
                    f"Supabase connected, but schema tables are not ready yet ({exc}). "
                    "Run backend/schema.sql in Supabase SQL Editor; using in-memory store for now."
                )

        # In-memory fallback tables matching schema.sql 1:1
        self._documents: Dict[str, DocumentRecord] = {}
        self._memories: Dict[str, MemoryRecord] = {}
        self._edges: Dict[str, EdgeRecord] = {}

    @property
    def is_live_supabase(self) -> bool:
        return self._use_supabase and self._supabase_client is not None

    async def insert_document(self, doc: DocumentRecord) -> DocumentRecord:
        if self.is_live_supabase:
            payload = {
                "id": doc.id,
                "title": doc.title,
                "source_type": doc.source_type,
                "project_name": doc.project_name,
                "team_name": doc.team_name,
                "author": doc.author,
                "original_language": doc.original_language,
                "raw_text": doc.raw_text,
                "translated_text": doc.translated_text,
                "doc_date": doc.doc_date.isoformat(),
                "created_at": doc.created_at.isoformat(),
            }
            self._supabase_client.table("documents").insert(payload).execute()
            return doc

        self._documents[doc.id] = doc
        return doc

    async def insert_memory(self, mem: MemoryRecord) -> MemoryRecord:
        if self.is_live_supabase:
            payload = {
                "id": mem.id,
                "document_id": mem.document_id,
                "memory_type": mem.memory_type,
                "summary": mem.summary,
                "rationale_or_constraint": mem.rationale_or_constraint,
                "status": mem.status,
                "project_name": mem.project_name,
                "team_name": mem.team_name,
                "memory_date": mem.memory_date.isoformat(),
                "confidence_score": mem.confidence_score,
                "embedding": mem.embedding,
            }
            self._supabase_client.table("memories").insert(payload).execute()
            return mem

        self._memories[mem.id] = mem
        return mem

    async def update_memory_status(self, memory_id: str, new_status: MemoryStatus) -> Optional[MemoryRecord]:
        """Historical memories are never deleted—only transitioned to SUPERSEDED or REVOKED_CANDIDATE."""
        if self.is_live_supabase:
            self._supabase_client.table("memories").update({"status": new_status}).eq("id", memory_id).execute()
            return await self.get_memory(memory_id)

        mem = self._memories.get(memory_id)
        if mem:
            updated = mem.model_copy(update={"status": new_status})
            self._memories[memory_id] = updated
            return updated
        return None

    async def insert_edge(self, edge: EdgeRecord) -> EdgeRecord:
        if self.is_live_supabase:
            payload = {
                "id": edge.id,
                "source_memory_id": edge.source_memory_id,
                "target_memory_id": edge.target_memory_id,
                "relation_type": edge.relation_type,
                "reasoning": edge.reasoning,
                "created_at": edge.created_at.isoformat(),
            }
            self._supabase_client.table("edges").insert(payload).execute()
            return edge

        self._edges[edge.id] = edge
        return edge

    async def get_document(self, document_id: str) -> Optional[DocumentRecord]:
        if self.is_live_supabase:
            res = self._supabase_client.table("documents").select("*").eq("id", document_id).limit(1).execute()
            if res.data:
                return DocumentRecord(**res.data[0])
            return None
        return self._documents.get(document_id)

    async def list_documents(self) -> List[DocumentRecord]:
        if self.is_live_supabase:
            res = self._supabase_client.table("documents").select("*").order("doc_date", desc=True).execute()
            return [DocumentRecord(**row) for row in (res.data or [])]
        return sorted(self._documents.values(), key=lambda d: d.doc_date, reverse=True)

    async def get_memory(self, memory_id: str) -> Optional[MemoryRecord]:
        if self.is_live_supabase:
            res = self._supabase_client.table("memories").select("*").eq("id", memory_id).limit(1).execute()
            if res.data:
                row = res.data[0]
                doc = await self.get_document(row["document_id"])
                return MemoryRecord(
                    **row,
                    doc_title=doc.title if doc else None,
                    original_language=doc.original_language if doc else None,
                )
            return None
        mem = self._memories.get(memory_id)
        if mem:
            doc = self._documents.get(mem.document_id)
            return mem.model_copy(
                update={
                    "doc_title": doc.title if doc else None,
                    "original_language": doc.original_language if doc else None,
                }
            )
        return None

    async def list_memories(self) -> List[MemoryRecord]:
        if self.is_live_supabase:
            docs = {d.id: d for d in await self.list_documents()}
            res = self._supabase_client.table("memories").select("*").order("memory_date", desc=True).execute()
            results: List[MemoryRecord] = []
            for row in res.data or []:
                doc = docs.get(row["document_id"])
                results.append(
                    MemoryRecord(
                        **row,
                        doc_title=doc.title if doc else None,
                        original_language=doc.original_language if doc else None,
                    )
                )
            return results

        results = []
        for mem in sorted(self._memories.values(), key=lambda m: m.memory_date, reverse=True):
            doc = self._documents.get(mem.document_id)
            results.append(
                mem.model_copy(
                    update={
                        "doc_title": doc.title if doc else None,
                        "original_language": doc.original_language if doc else None,
                    }
                )
            )
        return results

    async def list_edges(self) -> List[EdgeRecord]:
        if self.is_live_supabase:
            res = self._supabase_client.table("edges").select("*").order("created_at", desc=True).execute()
            return [EdgeRecord(**row) for row in (res.data or [])]
        return sorted(self._edges.values(), key=lambda e: e.created_at, reverse=True)

    async def get_edges_for_memory(self, memory_id: str) -> List[EdgeRecord]:
        edges = await self.list_edges()
        return [e for e in edges if e.source_memory_id == memory_id or e.target_memory_id == memory_id]

    async def match_memories(
        self,
        query_embedding: List[float],
        match_threshold: float = 0.50,
        match_count: int = 15,
    ) -> List[MemoryRecord]:
        """Vector similarity search via Supabase pgvector RPC or exact in-memory cosine similarity."""
        if self.is_live_supabase:
            docs = {d.id: d for d in await self.list_documents()}
            res = self._supabase_client.rpc(
                "match_memories",
                {
                    "query_embedding": query_embedding,
                    "match_threshold": match_threshold,
                    "match_count": match_count,
                },
            ).execute()
            matched: List[MemoryRecord] = []
            for row in res.data or []:
                doc = docs.get(row["document_id"])
                matched.append(
                    MemoryRecord(
                        **row,
                        doc_title=doc.title if doc else None,
                        original_language=doc.original_language if doc else None,
                    )
                )
            return matched

        scored: List[MemoryRecord] = []
        for mem in await self.list_memories():
            if not mem.embedding:
                continue
            sim = cosine_similarity(query_embedding, mem.embedding)
            if sim >= match_threshold:
                scored.append(mem.model_copy(update={"similarity": round(sim, 4)}))
        scored.sort(key=lambda m: m.similarity or 0.0, reverse=True)
        return scored[:match_count]

    async def count_documents(self) -> int:
        if self.is_live_supabase:
            res = self._supabase_client.table("documents").select("id", count="exact").execute()
            return res.count or 0
        return len(self._documents)

    async def clear_in_memory(self) -> None:
        if not self.is_live_supabase:
            self._documents.clear()
            self._memories.clear()
            self._edges.clear()


def new_uuid() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


_store_instance: Optional[MemoryStore] = None


def get_store() -> MemoryStore:
    global _store_instance
    if _store_instance is None:
        _store_instance = MemoryStore()
    return _store_instance
