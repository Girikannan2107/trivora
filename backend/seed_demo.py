"""Seed realistic cross-team institutional memory scenarios for Project Echo (backend/seed_demo.py)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Dict, List

from app.analyzer import analyze_document_dual_level
from app.db import MemoryStore, get_store, new_uuid, utc_now
from app.embeddings import EmbeddingAdapter
from app.mental_model import update_mental_model_on_ingest
from app.models import DocumentRecord, ExtractedKnowledgeUnit
from app.ruleset import validate_and_filter_units
from app.translator import TranslatorAdapter


DEMO_ARTIFACTS: List[Dict[str, object]] = [
    {
        "title": "Q1 Core API Gateway RFC — REST vs GraphQL Evaluation",
        "source_type": "pdf",
        "project_name": "Core-API-Platform",
        "team_name": "Platform Architecture",
        "author": "Ananya Iyer",
        "doc_date": datetime(2025, 2, 14, 10, 0, tzinfo=timezone.utc),
        "content": (
            "Decision: Standardized on paginated REST endpoints for external analytics consumers. "
            "Rejected GraphQL for analytics queries because N+1 resolver queries conflicted with "
            "pagination-heavy analytics workloads against primary PostgreSQL read replicas, causing p99 latency spikes above 1.8s."
        ),
        # Explicit pre-validated units ensure crisp deterministic seeding even without Gemma key
        "forced_units": [
            ExtractedKnowledgeUnit(
                memory_type="REJECTED_DECISION",
                summary="Rejected GraphQL for pagination-heavy analytics APIs",
                rationale_or_constraint=(
                    "N+1 resolver queries conflicted with pagination-heavy analytics workloads on PostgreSQL, "
                    "causing p99 latency spikes above 1.8s."
                ),
                confidence_score=0.96,
            ),
            ExtractedKnowledgeUnit(
                memory_type="DECISION",
                summary="Adopted cursor-paginated REST endpoints for Core Analytics API",
                rationale_or_constraint=(
                    "Predictable SQL query plans and bounded offset/cursor pagination kept PostgreSQL p99 latency under 180ms."
                ),
                confidence_score=0.93,
            ),
        ],
    },
    {
        "title": "Postgres Connection Saturation Postmortem #412",
        "source_type": "text",
        "project_name": "Checkout-Billing",
        "team_name": "Payments SRE",
        "author": "Rohan Deshmukh",
        "doc_date": datetime(2025, 6, 9, 15, 30, tzinfo=timezone.utc),
        "content": (
            "Problem & Solution: Fixed intermittent 504 connection pool exhaustion during flash sales by "
            "deploying PgBouncer in transaction pooling mode and moving session caches to Redis Cluster."
        ),
        "forced_units": [
            ExtractedKnowledgeUnit(
                memory_type="PROBLEM_SOLUTION",
                summary="Fixed 504 PostgreSQL connection pool exhaustion using PgBouncer transaction pooling and Redis Cluster",
                rationale_or_constraint=(
                    "Direct microservice connections exceeded max_connections during traffic bursts; "
                    "transaction-mode PgBouncer cut active backend connections by 82%."
                ),
                confidence_score=0.94,
            ),
        ],
    },
    {
        "title": "Chennai Platform Sync — Multilingual Meeting Transcript (Tamil-English)",
        "source_type": "transcript",
        "project_name": "Search-Discovery",
        "team_name": "Chennai Search Squad",
        "author": "Karthik Subramanian",
        "doc_date": datetime(2025, 9, 18, 11, 15, tzinfo=timezone.utc),
        "content": (
            "Karthik: நamma Search-Discovery service-la ippo vector recall romba slow-aa irukku. "
            "நாம் இப்போது raw JSONB scan வேண்டாம், ஏனென்றால் latency அதிகமாக இருக்கு. "
            "Decision: Adopted pgvector IVFFlat index with pre-filtered metadata partitions because full table scans degraded search p95 to 920ms."
        ),
        "forced_units": [
            ExtractedKnowledgeUnit(
                memory_type="DECISION",
                summary="Adopted pgvector IVFFlat index with partitioned metadata filters for Search-Discovery",
                rationale_or_constraint=(
                    "Full JSONB scans degraded Tamil/English hybrid search p95 latency to 920ms; "
                    "IVFFlat indexing reduced retrieval to 42ms."
                ),
                confidence_score=0.91,
            ),
        ],
    },
    {
        "title": "Q4 Streaming Pipeline Migration Deck — Kafka + ClickHouse OLAP Offload",
        "source_type": "pptx",
        "project_name": "Data-Infra-2026",
        "team_name": "Data Engineering",
        "author": "Meera Nair",
        "doc_date": datetime(2026, 1, 22, 9, 45, tzinfo=timezone.utc),
        "content": (
            "Constraint Change: Migrated all heavy analytics and pagination workloads off transactional PostgreSQL "
            "onto a real-time Kafka + Debezium CDC streaming pipeline feeding ClickHouse materialized views. "
            "N+1 GraphQL pagination pressure against OLTP Postgres is now completely eliminated."
        ),
        "forced_units": [
            ExtractedKnowledgeUnit(
                memory_type="CONSTRAINT_CHANGE",
                summary="Migrated analytics & pagination workloads off PostgreSQL onto Kafka CDC + ClickHouse streaming pipeline",
                rationale_or_constraint=(
                    "Streaming pipeline migration offloaded all analytical aggregations and pagination queries from OLTP Postgres, "
                    "eliminating the N+1 query bottleneck that originally blocked GraphQL analytics APIs."
                ),
                confidence_score=0.97,
            ),
        ],
    },
]


async def seed_demo_data(store: MemoryStore | None = None, reset_in_memory: bool = False) -> Dict[str, int]:
    """Populate realistic cross-team scenarios and trigger Self-Updating Mental Model edges."""
    db = store or get_store()
    if reset_in_memory and not db.is_live_supabase:
        await db.clear_in_memory()

    existing_count = await db.count_documents()
    if existing_count > 0 and not reset_in_memory:
        return {"documents": existing_count, "memories": len(await db.list_memories()), "edges": len(await db.list_edges())}

    translator = TranslatorAdapter()
    embedder = EmbeddingAdapter()

    created_docs = 0
    created_memories = 0
    created_edges = 0

    for item in DEMO_ARTIFACTS:
        raw_text = str(item["content"])
        trans = await translator.translate_to_english(raw_text)

        doc = DocumentRecord(
            id=new_uuid(),
            title=str(item["title"]),
            source_type=str(item["source_type"]),  # type: ignore[arg-type]
            project_name=str(item["project_name"]),
            team_name=str(item["team_name"]),
            author=str(item["author"]),
            original_language=trans.original_language,
            raw_text=raw_text,
            translated_text=trans.translated_text,
            doc_date=item["doc_date"],  # type: ignore[arg-type]
            created_at=utc_now(),
        )
        await db.insert_document(doc)
        created_docs += 1

        forced_units = item.get("forced_units")
        if forced_units:
            units = list(forced_units)  # type: ignore[arg-type]
        else:
            extraction, _ = await analyze_document_dual_level(
                trans.translated_text, doc.title, doc.project_name, doc.team_name
            )
            units = extraction.knowledge_units

        valid_memories, _ = validate_and_filter_units(
            units=units,
            document_id=doc.id,
            doc_title=doc.title,
            project_name=doc.project_name,
            team_name=doc.team_name,
            memory_date=doc.doc_date,
        )

        persisted = []
        for mem in valid_memories:
            emb = await embedder.embed_text(f"{mem.summary}. {mem.rationale_or_constraint}")
            mem_with_vec = mem.model_copy(update={"embedding": emb, "original_language": doc.original_language})
            await db.insert_memory(mem_with_vec)
            persisted.append(mem_with_vec)
            created_memories += 1

        updates, _ = await update_mental_model_on_ingest(persisted, store=db)
        created_edges += len(updates)

    return {"documents": created_docs, "memories": created_memories, "edges": created_edges}


if __name__ == "__main__":
    summary = asyncio.run(seed_demo_data(reset_in_memory=False))
    print(f"Seed complete: {summary}")
