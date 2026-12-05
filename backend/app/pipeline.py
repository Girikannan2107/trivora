"""Ingestion: one uploaded document → chunks, knowledge units, links, cemetery proposal, discovery.

Stages (each a step of one tracked ``ingestion`` run; the document's ``stage`` column shows
Queued → Processing → Ready, or Failed with the error, and a failed document can be reprocessed):

1. validate   — file type, size, duplicate (same bytes already uploaded and visible to the uploader)
2. parse      — PDF / DOCX / PPTX / MD / TXT / EML / CSV / VTT
3. translate  — Indic languages to English (original kept)
4. chunk      — by template (meeting, email, report, table, presentation, general)
5. extract    — decisions, issues, solutions, lessons, stops, changes, facts, ideas (LLM or heuristic)
6. embed      — chunk vectors (Gemini embeddings, or the local hashing encoder)
7. link       — supersede / contradiction proposals against older units of the same startup
8. cemetery   — a stopped project becomes a proposed cemetery record
9. discover   — Forgotten Knowledge Discovery for issues and ideas
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import HTTPException

from . import access, cemetery, db, discovery, memory, retrieval, review
from .concepts import concept_tokens
from .config import get_settings
from .embeddings import Embedder, EmbeddingUnavailable, hashing_embedding
from .extract import extract, technologies
from .governance import audit_event, log, setting
from .parsing import ParseError, chunk_document, classify_template, parse_file, safe_filename, sha256
from .tracking import tracked
from .translator import LANGUAGE_LABELS, translate_to_english


def _startup_row(name: Optional[str]) -> Optional[Dict[str, Any]]:
    if not name:
        return None
    s = db.one(db.select(db.startups).where(db.startups.c.name == name))
    if not s:
        raise HTTPException(400, f"Unknown startup '{name}'.")
    return s


def check_upload_rights(user: Dict[str, Any], startup: Optional[str], visibility: str) -> None:
    if visibility not in access.VISIBILITY:
        raise HTTPException(400, f"visibility must be one of {', '.join(access.VISIBILITY)}")
    if user["role"] == "founder":
        if startup not in (user.get("startups") or []):
            raise HTTPException(403, "Founders upload documents for their own startup only.")
    elif user["role"] == "mentor":
        if startup and startup not in (user.get("startups") or []):
            raise HTTPException(403, "Mentors upload for their assigned startups or for the hub.")


def ingest(user: Dict[str, Any], filename: str, data: bytes, title: str = "", startup: Optional[str] = None,
           visibility: str = "shared", doc_date: Optional[str] = None, author: str = "",
           sample: bool = False, run_discovery: bool = True, language: str = "") -> Dict[str, Any]:
    s = get_settings()
    filename = safe_filename(filename)
    startup = startup or None
    check_upload_rights(user, startup, visibility)
    srow = _startup_row(startup)
    if len(data) > s.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {s.MAX_UPLOAD_MB} MB.")
    if not data.strip():
        raise HTTPException(400, "The file is empty.")
    digest = sha256(data)
    dup = access.documents(access.scope_of(user), where=[db.documents.c.file_hash == digest], limit=1)
    if dup:
        raise HTTPException(409, f"This file was already uploaded as “{dup[0]['title']}”.")

    doc_id = db.new_id()
    doc = {"id": doc_id, "title": (title or filename.rsplit(".", 1)[0]).strip()[:400], "filename": filename,
           "file_hash": digest, "source_type": "text", "template": "general", "startup": startup,
           "cohort": srow["cohort"] if srow else "", "author": author or user.get("full_name") or "unknown",
           "owner": user["username"], "visibility": visibility,
           "original_language": language if language in LANGUAGE_LABELS else "auto", "raw_text": "",
           "text": "", "doc_date": doc_date or None, "created_at": db.iso(), "stage": "Queued", "error": "",
           "run_id": None, "sample": sample}
    db.insert_row(db.documents, doc)
    audit_event(user["username"], user["role"], "document.upload", f"{doc['title']} ({visibility})")
    process(doc_id, data, user["username"], run_discovery=run_discovery)
    return db.one(db.select(db.documents).where(db.documents.c.id == doc_id))


def process(doc_id: str, data: Optional[bytes], user: str = "system", run_discovery: bool = True) -> None:
    doc = db.one(db.select(db.documents).where(db.documents.c.id == doc_id))
    use_llm = bool(setting("llm_enabled"))
    db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(stage="Processing", error=""))
    try:
        with tracked("ingestion", f"Ingest · {doc['title']}", user,
                     params={"filename": doc["filename"], "visibility": doc["visibility"],
                             "startup": doc["startup"] or "hub"}) as run:
            db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(run_id=run.id))
            with run.step("parse") as st:
                if data is not None:
                    parsed = parse_file(doc["filename"], data)
                    raw = parsed.text
                else:  # reprocess from the stored text
                    from .parsing import Parsed

                    raw = doc["raw_text"]
                    parsed = Parsed(raw, doc["source_type"])
                if len(raw.strip()) < 20:
                    raise ParseError("No readable text found in this file.")
                st["detail"] = f"{parsed.source_type}, {len(raw):,} characters"
            with run.step("translate") as st:
                declared = doc["original_language"] if doc["original_language"] not in ("auto", "en", None, "") else None
                tr = translate_to_english(raw, enabled=bool(setting("translator_enabled")), declared=declared)
                parsed.text = tr.text
                st["status"], st["detail"] = ("completed" if tr.status == "translated" else "skipped"), tr.detail
            with run.step("chunk") as st:
                template = classify_template(parsed.text, parsed.source_type)
                chunks = chunk_document(parsed, template, doc["title"])
                if not chunks:
                    raise ParseError("The document produced no chunks.")
                st["detail"] = f"template {template}"
                st["counts"] = {"chunks": len(chunks)}
            # replace previous chunks / units of this document (reprocess)
            _clear_derived(doc_id)
            rows = [{"id": db.new_id(), "document_id": doc_id, "ord": c.ord, "section": c.section, "page": c.page,
                     "text": c.text, "embedding": None, "embed_signature": "",
                     "phrases": retrieval.phrases_of(f"{c.section}\n{c.text}"), "edited": False} for c in chunks]
            with run.step("embed") as st:
                emb = Embedder()
                texts = [f"{doc['title']} · {r['section']}\n{r['text']}" for r in rows]
                try:
                    vecs, sig = emb.embed(texts), emb.signature
                except EmbeddingUnavailable as exc:
                    vecs, sig = [hashing_embedding(t) for t in texts], f"hashing-lexical:{len(hashing_embedding('x'))}"
                    st["status"], st["detail"] = "fallback", f"Embedding API failed ({exc}); local encoder used."
                    log("WARN", "embed", f"{doc['title']}: {exc}")
                for r, v in zip(rows, vecs):
                    r["embedding"], r["embed_signature"] = v, sig
                st["detail"] = st["detail"] or sig
            db.insert_many(db.chunks, rows)
            with run.step("extract") as st:
                units, engine = extract(rows, doc["title"], use_llm)
                verify_below = float(setting("verify_below_confidence"))
                mem_rows = []
                for ci, u in units:
                    c = rows[ci]
                    mem_rows.append({
                        "id": db.new_id(), "document_id": doc_id, "chunk_id": c["id"], "kind": u.kind,
                        "statement": u.statement, "why": u.why, "who": u.who or "unknown",
                        "alternatives": u.alternatives, "status": "active", "startup": doc["startup"],
                        "valid_from": u.date if u.date and (not doc["doc_date"] or u.date <= doc["doc_date"]) else doc["doc_date"], "invalid_at": None, "recorded_at": db.iso(),
                        "confidence": u.confidence, "concepts": sorted(concept_tokens(f"{u.statement} {u.why}")),
                        "technologies": technologies(f"{u.statement} {u.why}"), "verified": False})
                db.insert_many(db.memories, mem_rows)
                for m in mem_rows:
                    if m["confidence"] < verify_below:
                        review.create("verify", m["id"], None, f"Extracted with confidence {m['confidence']:.2f}; "
                                      "a person should check it against the source.", m["confidence"],
                                      engine=engine, run_id=run.id)
                st["detail"] = f"engine {engine}"
                st["counts"] = {k: sum(1 for m in mem_rows if m["kind"] == k)
                                for k in sorted({m["kind"] for m in mem_rows})}
            db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(
                raw_text=raw, text=parsed.text, source_type=parsed.source_type, template=template,
                original_language=tr.original_language,
                stage="Ready"))
            retrieval.invalidate()
            with run.step("link") as st:
                st["counts"] = memory.link_document(doc_id, run.id)
            with run.step("cemetery") as st:
                rec = cemetery.propose_from_document(doc_id, run.id)
                st["detail"] = f"proposed {rec['ref']}: {rec['idea']}" if rec else "no stop recorded"
                if not rec:
                    st["status"] = "skipped"
            with run.step("discover") as st:
                if run_discovery:
                    st["counts"] = discovery.run_for_document(doc_id, user)
                else:
                    st["status"] = "skipped"
            with run.step("claims (F4)") as st:  # added after every existing step; never fails ingestion
                try:
                    from . import features

                    rep = features.extraction_report(doc_id)
                    st["counts"] = rep.get("counts", {})
                    st["detail"] = rep.get("summary", "")[:300]
                except Exception as exc:  # noqa: BLE001 — the existing steps above have already succeeded
                    st["status"], st["detail"] = "failed", f"F4 extractor: {exc}"[:300]
                    log("WARN", "layer", f"{doc['title']}: {exc}"[:500])
            run.log_metrics({"chunks": len(rows), "units": len(mem_rows)})
    except Exception as exc:
        msg = str(exc.detail) if isinstance(exc, HTTPException) else f"{exc}"
        db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(stage="Failed",
                                                                                     error=msg[:1000]))
        log("ERROR", "ingest", f"{doc['title']}: {msg}"[:500])
        if isinstance(exc, ParseError):
            raise HTTPException(422, msg) from exc
        raise


def _clear_derived(doc_id: str) -> None:
    from . import layer

    layer.clear_document(doc_id)
    mem_ids = [m["id"] for m in db.rows(db.select(db.memories.c.id).where(db.memories.c.document_id == doc_id))]
    if mem_ids:
        db.execute(db.delete(db.edges).where(db.or_(db.edges.c.source_id.in_(mem_ids),
                                                    db.edges.c.target_id.in_(mem_ids))))
        db.execute(db.delete(db.proposals).where(db.and_(db.proposals.c.state.in_(["open", "need_info"]),
                                                         db.or_(db.proposals.c.source_id.in_(mem_ids),
                                                                db.proposals.c.target_id.in_(mem_ids)))))
        db.execute(db.delete(db.discoveries).where(db.discoveries.c.item_id.in_(mem_ids)))
    db.execute(db.delete(db.memories).where(db.memories.c.document_id == doc_id))
    chunk_ids = [c["id"] for c in db.rows(db.select(db.chunks.c.id).where(db.chunks.c.document_id == doc_id))]
    if chunk_ids:
        db.execute(db.delete(db.revisions).where(db.revisions.c.chunk_id.in_(chunk_ids)))
    db.execute(db.delete(db.chunks).where(db.chunks.c.document_id == doc_id))


def reprocess(user: Dict[str, Any], doc_id: str) -> Dict[str, Any]:
    doc = access.document(access.scope_of(user), doc_id)
    if not access.can_edit_document(access.scope_of(user), doc):
        raise HTTPException(403, "Only the owner or the programme manager can reprocess this document.")
    if not doc["raw_text"]:
        raise HTTPException(409, "The original text was not stored (the file failed to parse). Upload it again.")
    audit_event(user["username"], user["role"], "document.reprocess", doc["title"])
    process(doc_id, None, user["username"])
    return db.one(db.select(db.documents).where(db.documents.c.id == doc_id))


def delete_document(user: Dict[str, Any], doc_id: str) -> None:
    doc = access.document(access.scope_of(user), doc_id)
    if not access.can_edit_document(access.scope_of(user), doc):
        raise HTTPException(403, "Only the owner or the programme manager can delete this document.")
    _clear_derived(doc_id)
    db.execute(db.delete(db.cemetery).where(db.and_(db.cemetery.c.state != "published", db.cemetery.c.id.in_(
        db.select(db.proposals.c.target_id).where(db.proposals.c.source_id == doc_id)))))
    db.execute(db.delete(db.proposals).where(db.proposals.c.source_id == doc_id))
    db.execute(db.delete(db.documents).where(db.documents.c.id == doc_id))
    retrieval.invalidate()
    audit_event(user["username"], user["role"], "document.delete", doc["title"], doc["visibility"], "deleted")


def change_visibility(user: Dict[str, Any], doc_id: str, visibility: str) -> Dict[str, Any]:
    scope = access.scope_of(user)
    doc = access.document(scope, doc_id)
    if not access.can_edit_document(scope, doc):
        raise HTTPException(403, "Only the owner or the programme manager can change visibility.")
    if visibility not in access.VISIBILITY:
        raise HTTPException(400, "Unknown visibility.")
    db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(visibility=visibility))
    retrieval.invalidate()
    audit_event(user["username"], user["role"], "document.visibility", doc["title"], doc["visibility"], visibility)
    return db.one(db.select(db.documents).where(db.documents.c.id == doc_id))


def edit_chunk(user: Dict[str, Any], chunk_id: str, text: str, note: str = "") -> Dict[str, Any]:
    scope = access.scope_of(user)
    c = access.chunk(scope, chunk_id)
    doc = access.document(scope, c["document_id"])
    if not access.can_edit_document(scope, doc):
        raise HTTPException(403, "Only the owner or the programme manager can edit chunks.")
    text = text.strip()
    if len(text) < 10:
        raise HTTPException(400, "A chunk needs at least 10 characters.")
    emb = Embedder()
    try:
        vec, sig = emb.embed_one(f"{doc['title']} · {c['section']}\n{text}"), emb.signature
    except EmbeddingUnavailable:
        vec, sig = hashing_embedding(text), "hashing-lexical:768"
    db.insert_row(db.revisions, {"id": db.new_id(), "chunk_id": chunk_id, "before": c["text"], "after": text,
                                 "by": user["username"], "at": db.iso(), "note": note[:500]})
    db.execute(db.update(db.chunks).where(db.chunks.c.id == chunk_id).values(
        text=text, edited=True, embedding=vec, embed_signature=sig,
        phrases=retrieval.phrases_of(f"{c['section']}\n{text}")))
    retrieval.invalidate()
    try:  # F4 re-runs on an edited document (its own tables only)
        from . import features

        features.extraction_report(doc["id"])
    except Exception as exc:  # noqa: BLE001
        log("WARN", "layer", f"chunk edit re-extract: {exc}"[:500])
    audit_event(user["username"], user["role"], "chunk.edit", f"{doc['title']} #{c['ord']}", c["text"][:200], text[:200])
    return db.one(db.select(db.chunks).where(db.chunks.c.id == chunk_id))


def reembed_all(user: str = "system") -> Dict[str, int]:
    """Re-embed every chunk with the current encoder (after changing the embedding provider)."""
    emb = Embedder()
    rows = db.rows(db.select(db.chunks.c.id, db.chunks.c.text, db.chunks.c.section, db.chunks.c.document_id))
    titles = {d["id"]: d["title"] for d in db.rows(db.select(db.documents.c.id, db.documents.c.title))}
    with tracked("maintenance", "Re-embed all chunks", user) as run:
        vecs = emb.embed([f"{titles.get(r['document_id'], '')} · {r['section']}\n{r['text']}" for r in rows])
        for r, v in zip(rows, vecs):
            db.execute(db.update(db.chunks).where(db.chunks.c.id == r["id"]).values(embedding=v,
                                                                                    embed_signature=emb.signature))
        run.log_metric("chunks", len(rows))
    retrieval.invalidate()
    return {"chunks": len(rows)}
