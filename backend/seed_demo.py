"""Seed realistic cross-cohort Incubation Hub scenarios for Project Echo (backend/seed_demo.py)."""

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
        "title": "Cohort-02 FinSetu Pitch & Mentor Review — Digital Credit Underwriting vs Physical KYC",
        "source_type": "pdf",
        "project_name": "FinSetu-UPI",
        "team_name": "FinTech & Regulatory Pod",
        "author": "Ananya Iyer (EIR)",
        "doc_date": datetime(2025, 2, 14, 10, 0, tzinfo=timezone.utc),
        "content": (
            "Rejected instant Account Aggregator digital credit underwriting without physical KYC because "
            "RBI digital lending KYC checks and manual bank-statement verification took 4 days, causing 68% "
            "onboarding drop-off for Tier-3 rural merchants. "
            "Decision: Adopted assisted BC-agent physical KYC onboarding for rural merchant credit underwriting."
        ),
        "forced_units": [
            ExtractedKnowledgeUnit(
                memory_type="REJECTED_DECISION",
                summary="Rejected instant Account Aggregator digital credit underwriting without physical KYC",
                rationale_or_constraint=(
                    "RBI digital lending KYC checks and manual bank-statement verification took 4 days, "
                    "causing 68% onboarding drop-off for Tier-3 rural merchants."
                ),
                confidence_score=0.96,
            ),
            ExtractedKnowledgeUnit(
                memory_type="DECISION",
                summary="Adopted assisted BC-agent physical KYC onboarding for rural merchant credit underwriting",
                rationale_or_constraint=(
                    "Field BC-agents verified merchant shop documents in person, bringing underwriting approval "
                    "completion up to 79% despite slower turnaround."
                ),
                confidence_score=0.93,
            ),
        ],
    },
    {
        "title": "Cohort-03 MedScan Postmortem — Rural Clinic Tablet Offline Sync Drops",
        "source_type": "text",
        "project_name": "MedScan-Vernacular",
        "team_name": "HealthTech & Field Ops Pod",
        "author": "Rohan Deshmukh (Founder)",
        "doc_date": datetime(2025, 6, 9, 15, 30, tzinfo=timezone.utc),
        "content": (
            "Problem & Solution: Fixed intermittent clinic tablet offline sync drops and duplicate patient records "
            "by implementing a local-first SQLite outbox queue with idempotent UUID batch sync on reconnect."
        ),
        "forced_units": [
            ExtractedKnowledgeUnit(
                memory_type="PROBLEM_SOLUTION",
                summary="Fixed rural clinic tablet offline sync drops and duplicate patient records using local-first SQLite outbox + idempotent batch sync",
                rationale_or_constraint=(
                    "Direct REST writes failed mid-consultation in low-connectivity clinics; deterministic client UUIDs "
                    "and SQLite outbox retries eliminated duplicate patient rows."
                ),
                confidence_score=0.95,
            ),
        ],
    },
    {
        "title": "Cohort-03 AgriPulse Mentor Sync — Tamil-English Voice Onboarding Review",
        "source_type": "transcript",
        "project_name": "AgriPulse-Tamil",
        "team_name": "AgriTech & Vernacular AI Pod",
        "author": "Karthik Subramanian (Mentor)",
        "doc_date": datetime(2025, 9, 18, 11, 15, tzinfo=timezone.utc),
        "content": (
            "Karthik: நamma AgriPulse farmer app-la voice onboarding romba slow-aa irukku. "
            "நாம் இப்போது raw WAV audio upload வேண்டாம், ஏனென்றால் rural 3G bandwidth அதிகமாக fail ஆகுது. "
            "Decision: Adopted client-side compressed Opus audio chunking with Sarvam Indic ASR because raw WAV uploads timed out on rural 3G networks."
        ),
        "forced_units": [
            ExtractedKnowledgeUnit(
                memory_type="DECISION",
                summary="Adopted client-side Opus voice chunking with Sarvam Indic ASR for farmer onboarding",
                rationale_or_constraint=(
                    "Uncompressed WAV voice uploads timed out on rural 3G bandwidth; 16kbps Opus chunking cut "
                    "payload size by 88% and raised voice onboarding completion from 41% to 89%."
                ),
                confidence_score=0.92,
            ),
        ],
    },
    {
        "title": "2026 Incubation Hub Policy Update — RBI Account Aggregator & DigiLocker e-KYC Sandbox Live",
        "source_type": "pptx",
        "project_name": "Hub-Regulatory-Sandbox-2026",
        "team_name": "Incubation Hub Policy Desk",
        "author": "Meera Nair (Program Director)",
        "doc_date": datetime(2026, 1, 22, 9, 45, tzinfo=timezone.utc),
        "content": (
            "Constraint Change: Integrated RBI Account Aggregator + DigiLocker instant e-KYC Sandbox and OCEN 4.0 APIs "
            "across the Incubation Hub, cutting rural merchant KYC and bank-statement verification from 4 days to 18 seconds. "
            "The physical KYC bottleneck that forced FinSetu-UPI to reject instant digital credit underwriting is now eliminated."
        ),
        "forced_units": [
            ExtractedKnowledgeUnit(
                memory_type="CONSTRAINT_CHANGE",
                summary="RBI Account Aggregator + DigiLocker instant e-KYC Sandbox & OCEN 4.0 went live across the Incubation Hub",
                rationale_or_constraint=(
                    "Automated consent-based bank-statement verification and e-KYC cut onboarding turnaround from 4 days to 18 seconds, "
                    "eliminating the physical KYC blocker behind rejected instant digital credit underwriting."
                ),
                confidence_score=0.97,
            ),
        ],
    },
]


async def seed_demo_data(store: MemoryStore | None = None, reset_in_memory: bool = False) -> Dict[str, int]:
    """Populate realistic cross-cohort Incubation Hub scenarios and trigger Self-Updating Mental Model edges."""
    db = store or get_store()
    if reset_in_memory and not db.is_live_supabase:
        await db.clear_in_memory()

    existing_count = await db.count_documents()
    if existing_count > 0 and not reset_in_memory:
        return {
            "documents": existing_count,
            "memories": len(await db.list_memories()),
            "edges": len(await db.list_edges()),
        }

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

        valid_memories, _, _ = validate_and_filter_units(
            units=units,
            document_id=doc.id,
            doc_title=doc.title,
            project_name=doc.project_name,
            team_name=doc.team_name,
            memory_date=doc.doc_date,
            existing_memories=await db.list_memories(),
        )

        persisted = []
        for mem in valid_memories:
            emb = await embedder.embed_text(f"{mem.summary}. {mem.rationale_or_constraint}")
            mem_with_vec = mem.model_copy(
                update={"embedding": emb, "original_language": doc.original_language}
            )
            await db.insert_memory(mem_with_vec)
            persisted.append(mem_with_vec)
            created_memories += 1

        updates, _ = await update_mental_model_on_ingest(persisted, store=db)
        created_edges += len(updates)

    return {"documents": created_docs, "memories": created_memories, "edges": created_edges}


if __name__ == "__main__":
    summary = asyncio.run(seed_demo_data(reset_in_memory=False))
    print(f"Incubation Hub seed complete: {summary}")
