"""FastAPI entrypoint for Project Echo (TRIVORA 2026) — backend/app/main.py."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .analyzer import analyze_document_dual_level
from .config import get_settings
from .db import get_store, new_uuid, utc_now
from .embeddings import EmbeddingAdapter
from .ingest import extract_document_content
from .mental_model import detect_deja_vu, update_mental_model_on_ingest
from .models import (
    AskRequest,
    AskResponse,
    DejaVuRequest,
    DejaVuResponse,
    DocumentRecord,
    IngestResponse,
    IngestTextRequest,
    PipelineStepStatus,
    SourceType,
)
from .rag_chat import answer_grounded_question
from .ruleset import get_ruleset_policy, validate_and_filter_units
from .translator import TranslatorAdapter

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = get_store()
    if settings.AUTO_SEED_DEMO:
        try:
            count = await store.count_documents()
            if count == 0:
                from seed_demo import seed_demo_data

                await seed_demo_data(store=store)
        except Exception:
            # Never block startup if seed encounters an external DB issue
            pass
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="Cloud-Hosted Organizational Memory & Institutional Déjà Vu System",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check() -> Dict[str, Any]:
    store = get_store()
    return {
        "status": "ok",
        "service": "project-echo-backend",
        "supabase_live": store.is_live_supabase,
    }


@app.get("/api/status")
async def system_status() -> Dict[str, Any]:
    store = get_store()
    docs = await store.list_documents()
    memories = await store.list_memories()
    edges = await store.list_edges()
    connectors = settings.connector_status()
    connectors["supabase"] = {
        "configured": bool(settings.SUPABASE_URL and settings.effective_supabase_key),
        "mode": "live" if store.is_live_supabase else "in_memory_stub",
        "warning": store.supabase_warning,
    }
    return {
        "connectors": connectors,
        "counts": {
            "documents": len(docs),
            "memories": len(memories),
            "edges": len(edges),
            "active_memories": sum(1 for m in memories if m.status == "ACTIVE"),
            "superseded_memories": sum(1 for m in memories if m.status == "SUPERSEDED"),
            "revoked_candidates": sum(1 for m in memories if m.status == "REVOKED_CANDIDATE"),
        },
    }


async def _run_ingestion_pipeline(
    title: str,
    project_name: str,
    team_name: str,
    author: str,
    doc_date: datetime,
    filename: str,
    file_bytes: Optional[bytes] = None,
    raw_text_override: Optional[str] = None,
    explicit_source_type: Optional[SourceType] = None,
) -> IngestResponse:
    store = get_store()
    translator = TranslatorAdapter()
    embedder = EmbeddingAdapter()

    # Step 1: Multi-format parse / Local OCR
    ingested = await extract_document_content(
        filename=filename,
        file_bytes=file_bytes,
        raw_text_override=raw_text_override,
        explicit_source_type=explicit_source_type,
    )
    if not ingested.raw_text:
        raise HTTPException(status_code=400, detail="No extractable text found in uploaded artifact.")

    # Step 2: Indic language detection & translation
    trans = await translator.translate_to_english(ingested.raw_text)

    # Persist Document (preserve original_language & raw_text)
    doc = DocumentRecord(
        id=new_uuid(),
        title=title.strip(),
        source_type=ingested.source_type,
        project_name=project_name.strip(),
        team_name=team_name.strip(),
        author=author.strip() or "Engineering Team",
        original_language=trans.original_language,
        raw_text=ingested.raw_text,
        translated_text=trans.translated_text,
        doc_date=doc_date,
        created_at=utc_now(),
    )
    await store.insert_document(doc)

    # Step 3: Gemma 4 + LightRAG Dual-Level Extraction
    extraction, analyzer_step = await analyze_document_dual_level(
        translated_text=doc.translated_text,
        title=doc.title,
        project_name=doc.project_name,
        team_name=doc.team_name,
    )

    # Step 4: Deterministic Incubation Hub Ruleset (R1-R6)
    existing_memories = await store.list_memories()
    valid_memories, filtered_count, ruleset_audit = validate_and_filter_units(
        units=extraction.knowledge_units,
        document_id=doc.id,
        doc_title=doc.title,
        project_name=doc.project_name,
        team_name=doc.team_name,
        memory_date=doc.doc_date,
        existing_memories=existing_memories,
    )

    persisted_memories = []
    for mem in valid_memories:
        vec = await embedder.embed_text(f"{mem.summary}. {mem.rationale_or_constraint}")
        mem_with_vec = mem.model_copy(
            update={
                "embedding": vec,
                "original_language": doc.original_language,
            }
        )
        await store.insert_memory(mem_with_vec)
        persisted_memories.append(mem_with_vec)

    # Step 5: Self-Updating Mental Model
    updates, mm_step = await update_mental_model_on_ingest(persisted_memories, store=store)

    pipeline_steps: List[PipelineStepStatus] = [
        ingested.ocr_step,
        trans.step_status,
        analyzer_step,
        mm_step,
    ]

    return IngestResponse(
        document=doc,
        pipeline_steps=pipeline_steps,
        entities=extraction.entities,
        memories_created=[m.model_copy(update={"embedding": None}) for m in persisted_memories],
        filtered_low_confidence_count=filtered_count,
        ruleset_audit=ruleset_audit,
        mental_model_updates=updates,
    )


@app.post("/api/ingest", response_model=IngestResponse)
async def ingest_file(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    project_name: str = Form("Core-Platform"),
    team_name: str = Form("Engineering"),
    author: str = Form("Team Member"),
    doc_date: Optional[str] = Form(None),
) -> IngestResponse:
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    parsed_date = utc_now()
    if doc_date:
        try:
            parsed_date = datetime.fromisoformat(doc_date.replace("Z", "+00:00"))
        except ValueError:
            parsed_date = utc_now()

    return await _run_ingestion_pipeline(
        title=title or (file.filename or "Uploaded Artifact"),
        project_name=project_name,
        team_name=team_name,
        author=author,
        doc_date=parsed_date,
        filename=file.filename or "artifact.txt",
        file_bytes=file_bytes,
    )


@app.post("/api/ingest/text", response_model=IngestResponse)
async def ingest_text(payload: IngestTextRequest) -> IngestResponse:
    return await _run_ingestion_pipeline(
        title=payload.title,
        project_name=payload.project_name,
        team_name=payload.team_name,
        author=payload.author,
        doc_date=payload.doc_date or utc_now(),
        filename=f"{payload.title}.txt",
        raw_text_override=payload.content,
        explicit_source_type=payload.source_type,
    )


@app.post("/api/deja-vu", response_model=DejaVuResponse)
async def check_deja_vu(payload: DejaVuRequest) -> DejaVuResponse:
    return await detect_deja_vu(
        query_text=payload.query_text,
        current_project=payload.current_project,
        top_k=payload.top_k,
    )


@app.post("/api/ask", response_model=AskResponse)
async def ask_memory(payload: AskRequest) -> AskResponse:
    return await answer_grounded_question(payload)


@app.get("/api/documents")
async def list_documents() -> List[DocumentRecord]:
    store = get_store()
    return await store.list_documents()


@app.get("/api/memories")
async def list_memories() -> List[Dict[str, Any]]:
    store = get_store()
    memories = await store.list_memories()
    return [m.model_copy(update={"embedding": None}).model_dump() for m in memories]


@app.get("/api/graph")
async def get_memory_graph() -> Dict[str, Any]:
    store = get_store()
    memories = await store.list_memories()
    edges = await store.list_edges()
    docs = await store.list_documents()
    return {
        "nodes": [m.model_copy(update={"embedding": None}).model_dump() for m in memories],
        "edges": [e.model_dump() for e in edges],
        "documents": [
            {
                "id": d.id,
                "title": d.title,
                "source_type": d.source_type,
                "project_name": d.project_name,
                "team_name": d.team_name,
                "original_language": d.original_language,
                "doc_date": d.doc_date.isoformat(),
            }
            for d in docs
        ],
    }


@app.get("/api/ruleset")
async def get_ruleset() -> Dict[str, Any]:
    return get_ruleset_policy()


@app.post("/api/seed")
async def trigger_seed(reset: bool = False) -> Dict[str, int]:
    from seed_demo import seed_demo_data

    return await seed_demo_data(store=get_store(), reset_in_memory=reset)
