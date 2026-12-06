"""Ingestion: one uploaded document → chunks, knowledge units, links, cemetery proposal, discovery.

Stages (each a step of one tracked ``ingestion`` run; the document's ``stage`` column shows
Queued → Processing → Ready, or Failed with the error, and a failed document can be reprocessed):

1. validate   — file type, size, empty file, duplicate bytes, upload rights, R2 document date
2. parse      — PDF / DOCX / PPTX / MD / TXT / EML / CSV / VTT (images are refused: no OCR engine)
3. translate  — the 22 scheduled Indian languages to English (original kept)
4. chunk      — by template (meeting, email, report, table, presentation, general)
5. extract    — decisions, issues, solutions, lessons, stops, changes, facts, ideas (LLM or heuristic)
6. rules      — R1–R4 on the extracted units (see :mod:`app.rules`)
7. embed      — chunk vectors (Gemini embeddings, or the local hashing encoder)
8. index      — chunks and units stored; the retrieval index (BM25 + vectors + phrase graph) rebuilt
9. link       — supersede / contradiction proposals against older units of the same startup (R5)
10. cemetery  — a stopped project becomes a proposed cemetery record
11. discover  — Forgotten Knowledge Discovery for issues and ideas
12. claims    — the F4 knowledge layer (never fails ingestion)

Reprocessing keeps the id of every unit that is extracted again (so links, verifications and
discovery feedback a person gave survive); units that are no longer extracted are retired under R6.
"""

from __future__ import annotations

import time
from typing import Any, Dict, Optional

from fastapi import HTTPException

from . import access, cemetery, db, discovery, memory, retrieval, review, rules
from .concepts import concept_tokens
from .config import get_settings
from .embeddings import Embedder, EmbeddingUnavailable, hashing_embedding
from .extract import Unit, chunk_units, finish_units, technologies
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
    rules.check_document_date(doc_date, sample)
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
    checks = (f"{filename}: {len(data):,} bytes (limit {s.MAX_UPLOAD_MB} MB), not empty, new content "
              f"(sha256 {digest[:12]}…), {user['role']} may upload {visibility} for {startup or 'the hub'}, "
              f"date {doc_date or 'unknown'}")
    progress = process(doc_id, data, user["username"], run_discovery=run_discovery, validated=checks)
    return {**db.one(db.select(db.documents).where(db.documents.c.id == doc_id)), "progress": progress}


class IngestPaused(Exception):
    """A large upload saved its progress before the request's time budget ran out; it continues in the next
    request (``continue_processing``). The run ends as PAUSED, not FAILED."""

    run_status = "PAUSED"

    def __init__(self, phase: str, done: int, total: int) -> None:
        super().__init__(f"{phase}: {done}/{total}")
        self.phase, self.done, self.total = phase, done, total

    def progress(self) -> Dict[str, Any]:
        return {"phase": self.phase, "done": self.done, "total": self.total}


def _budget_s() -> float:
    s = get_settings()
    if s.INGEST_BUDGET_S > 0:
        return float(s.INGEST_BUDGET_S)
    return 30.0 if s.on_vercel else 0.0


def _work(doc_id: str) -> list:
    return db.rows(db.select(db.ingest_work).where(db.ingest_work.c.document_id == doc_id)
                   .order_by(db.ingest_work.c.ord))


def _clear_work(doc_id: str) -> None:
    db.execute(db.delete(db.ingest_work).where(db.ingest_work.c.document_id == doc_id))


def has_saved_work(doc_id: str) -> bool:
    return bool(db.scalar(db.select(db.func.count()).select_from(db.ingest_work)
                          .where(db.ingest_work.c.document_id == doc_id)))


def process(doc_id: str, data: Optional[bytes], user: str = "system", run_discovery: bool = True,
            validated: str = "", resume: bool = False, budget_s: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Process a document. Returns None when it is finished, or the progress when it paused to continue in
    the next request (only when a time budget is set: on Vercel, or with ``budget_s``)."""
    t0 = time.monotonic()
    budget = _budget_s() if budget_s is None else float(budget_s)

    def over(fraction: float = 1.0) -> bool:
        return budget > 0 and time.monotonic() - t0 > budget * fraction

    doc = db.one(db.select(db.documents).where(db.documents.c.id == doc_id))
    use_llm = bool(setting("llm_enabled"))
    work = _work(doc_id) if resume else []
    if not work:
        resume = False
        _clear_work(doc_id)  # a fresh start (upload or reprocess) never reuses earlier saved work
    db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(stage="Processing", error=""))
    try:
        with tracked("ingestion", f"Ingest · {doc['title']}" + (" (continued)" if resume else ""), user,
                     params={"filename": doc["filename"], "visibility": doc["visibility"],
                             "startup": doc["startup"] or "hub"}, live=True) as run:
            db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(run_id=run.id))
            with run.step("validate") as st:
                if validated:
                    st["detail"] = validated[:300]
                elif resume:
                    st["status"], st["detail"] = "skipped", "Continuing a large upload; validated when it arrived."
                else:  # reprocess: the upload was validated when it arrived
                    st["status"], st["detail"] = "skipped", "Reprocessing stored text; validated at upload."
            if resume:
                raw, text_en = doc["raw_text"], doc["text"]
                source_type, template, orig_lang = doc["source_type"], doc["template"], doc["original_language"]
                for name in ("parse", "translate", "chunk"):
                    run.add_step(name, "skipped", f"Done in an earlier request; {len(work)} chunk(s) saved.")
            else:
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
                    st["status"] = {"translated": "completed", "failed": "fallback"}.get(tr.status, "skipped")
                    st["detail"] = tr.detail
                    if tr.status == "failed":
                        log("WARN", "translate", f"{doc['title']}: {tr.detail}"[:500])
                with run.step("chunk") as st:
                    template = classify_template(parsed.text, parsed.source_type)
                    chunks = chunk_document(parsed, template, doc["title"])
                    if not chunks:
                        raise ParseError("The document produced no chunks.")
                    st["detail"] = f"template {template}"
                    st["counts"] = {"chunks": len(chunks)}
                text_en, source_type, orig_lang = parsed.text, parsed.source_type, tr.original_language
                work = [{"id": db.new_id(), "document_id": doc_id, "ord": c.ord, "section": c.section, "page": c.page,
                         "text": c.text, "units": None, "engine": "", "embedding": None, "embed_signature": ""}
                        for c in chunks]
                if budget > 0:  # saved, so that a request that runs out of time can hand over to the next one
                    db.insert_many(db.ingest_work, work)
                    db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(
                        raw_text=raw, text=text_en, source_type=source_type, template=template,
                        original_language=orig_lang))
            rows = [{"id": w["id"], "document_id": doc_id, "ord": w["ord"], "section": w["section"], "page": w["page"],
                     "text": w["text"], "embedding": None, "embed_signature": "",
                     "phrases": [], "edited": False} for w in work]  # phrases: built once, in the index step
            changed: Dict[str, Dict[str, Any]] = {}

            def pause(phase: str, done: int) -> None:
                db.update_many(db.ingest_work, list(changed.values()), ("units", "engine", "embedding", "embed_signature"))
                raise IngestPaused(phase, done, len(work))

            with run.step("extract") as st:
                todo = [w for w in work if w["units"] is None]
                for n, w in enumerate(todo):
                    if n and over():
                        break  # at least one chunk per request, so every request makes progress
                    units_, eng = chunk_units(w, w["ord"], doc["title"], use_llm)
                    w["units"], w["engine"] = [u.model_dump() for u in units_], eng
                    changed[w["id"]] = w
                left = sum(1 for w in work if w["units"] is None)
                if left:
                    st["status"], st["detail"] = "paused", f"{len(work) - left}/{len(work)} chunk(s) read; continues in the next request"
            if left:
                pause("extract", len(work) - left)
            per_chunk = [[Unit(**u) for u in w["units"]] for w in work]
            units, engine = finish_units(per_chunk, [(w["section"], w["text"]) for w in work],
                                         "llm" if any(w["engine"] == "llm" for w in work) else "heuristic")
            candidates = []
            for ci, u in units:
                c = rows[ci]
                candidates.append({
                    "id": db.new_id(), "document_id": doc_id, "chunk_id": c["id"], "kind": u.kind,
                    "statement": u.statement, "why": u.why, "who": u.who or "unknown",
                    "alternatives": u.alternatives, "status": "active", "startup": doc["startup"],
                    "valid_from": u.date if u.date and (not doc["doc_date"] or u.date <= doc["doc_date"]) else doc["doc_date"],
                    "invalid_at": None, "recorded_at": db.iso(),
                    "confidence": u.confidence, "concepts": sorted(concept_tokens(f"{u.statement} {u.why}")),
                    "technologies": technologies(f"{u.statement} {u.why}"), "verified": False})
            run.steps[-1]["detail"] = run.steps[-1]["detail"] or f"engine {engine}"
            run.steps[-1]["counts"] = {k: sum(1 for m in candidates if m["kind"] == k)
                                       for k in sorted({m["kind"] for m in candidates})}
            with run.step("rules") as st:
                mem_rows, report = rules.apply_unit_rules(doc, [r["id"] for r in rows], candidates)
                st["detail"] = rules.summary(report)[:300]
                st["counts"] = {"extracted": len(candidates), "stored": len(mem_rows),
                                **{f"{k}.{n}": v for k in ("R1", "R2", "R3", "R4")
                                   for n, v in report[k].items() if n != "checked"}}
                if report["refused"]:
                    run.set_tag("rules.refused", "; ".join(f"{r['rule']}: {r['statement']} ({r['why']})"
                                                           for r in report["refused"])[:4000])
            with run.step("embed") as st:
                emb = Embedder()
                todo = [w for w in work if w["embedding"] is None]
                fallback = ""
                for b in range(0, len(todo), 90):
                    if b and over():
                        break
                    batch = todo[b:b + 90]
                    texts = [f"{doc['title']} · {w['section']}\n{w['text']}" for w in batch]
                    if not fallback:
                        try:
                            vecs, sig = emb.embed(texts), emb.signature
                        except EmbeddingUnavailable as exc:
                            fallback = str(exc)
                            log("WARN", "embed", f"{doc['title']}: {exc}")
                    if fallback:  # the local encoder is fast: finish every remaining chunk with it now
                        batch = [w for w in todo if w["embedding"] is None]
                        dim = get_settings().EMBEDDING_DIM
                        vecs, sig = [hashing_embedding(f"{doc['title']} · {w['section']}\n{w['text']}", dim)
                                     for w in batch], f"hashing-lexical:{dim}"
                    for w, v in zip(batch, vecs):
                        w["embedding"], w["embed_signature"] = v, sig
                        changed[w["id"]] = w
                left = sum(1 for w in work if w["embedding"] is None)
                if fallback:
                    st["status"], st["detail"] = "fallback", f"Embedding API failed ({fallback}); local encoder used."
                elif left:
                    st["status"], st["detail"] = "paused", f"{len(work) - left}/{len(work)} vector(s); continues in the next request"
                sigs = sorted({w["embed_signature"] for w in work if w["embed_signature"]})
                st["detail"] = st["detail"] or f"{', '.join(sigs)}, {len(work)} vector(s)"
            if left:
                pause("embed", len(work) - left)
            for r, w in zip(rows, work):
                r["embedding"], r["embed_signature"] = w["embedding"], w["embed_signature"]
            if changed and budget > 0 and over(0.5) and len(work) > 50:
                # the steps below rebuild the index and search the memory: give them a fresh request
                pause("index", len(work))
            with run.step("index") as st:
                old = {(m["kind"], m["statement"].lower()): m for m in
                       db.rows(db.select(db.memories).where(db.memories.c.document_id == doc_id))}
                _clear_chunks(doc_id)  # reprocess: chunks are rebuilt; units are matched below
                for r in rows:
                    r["phrases"] = retrieval.phrases_of(f"{r['section']}\n{r['text']}")
                db.insert_many(db.chunks, rows)
                kept, new_rows = 0, []
                for m in mem_rows:
                    prev = old.pop((m["kind"], m["statement"].lower()), None)
                    if prev:  # the same unit again: keep its id, status, verification and links
                        db.execute(db.update(db.memories).where(db.memories.c.id == prev["id"]).values(
                            chunk_id=m["chunk_id"], why=m["why"], who=m["who"], alternatives=m["alternatives"],
                            confidence=m["confidence"], concepts=m["concepts"], technologies=m["technologies"],
                            valid_from=m["valid_from"] if prev["status"] == "active" else prev["valid_from"]))
                        m.update(id=prev["id"], verified=prev["verified"], status=prev["status"])
                        kept += 1
                    else:
                        new_rows.append(m)
                db.insert_many(db.memories, new_rows)
                retired = rules.retire_units([m["id"] for m in old.values()],
                                             f"no longer extracted from “{doc['title']}”", user) if old else {}
                verify_below = float(setting("verify_below_confidence"))
                for m in mem_rows:
                    if m["confidence"] < verify_below and not m["verified"] and m["status"] != "revoked":
                        review.create("verify", m["id"], None, f"Extracted with confidence {m['confidence']:.2f}; "
                                      "a person should check it against the source.", m["confidence"],
                                      engine=engine, run_id=run.id)
                db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(
                    raw_text=raw, text=text_en, source_type=source_type, template=template,
                    original_language=orig_lang, stage="Ready"))
                _clear_work(doc_id)
                retrieval.invalidate()
                st["counts"] = {"chunks": len(rows), "units_new": len(new_rows), "units_kept": kept,
                                "units_retired": len(old)}
                st["detail"] = (f"{len(rows)} chunk(s), {len(mem_rows)} unit(s) stored"
                                + (f"; R6 retired {len(old)} unit(s), closed {retired.get('links_closed', 0)} "
                                   "confirmed link(s)" if old else ""))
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
            run.log_metrics({"chunks": len(rows), "units": len(mem_rows), "units_extracted": len(candidates),
                             "units_refused": len(report["refused"])})
    except IngestPaused as paused:
        log("INFO", "ingest", f"{doc['title']}: paused at {paused.phase} {paused.done}/{paused.total}")
        return paused.progress()
    except Exception as exc:
        msg = str(exc.detail) if isinstance(exc, HTTPException) else f"{exc}"
        db.execute(db.update(db.documents).where(db.documents.c.id == doc_id).values(stage="Failed",
                                                                                     error=msg[:1000]))
        log("ERROR", "ingest", f"{doc['title']}: {msg}"[:500])
        if isinstance(exc, ParseError):
            raise HTTPException(422, msg) from exc
        raise


def _clear_chunks(doc_id: str) -> None:
    """Remove a document's chunks, their edit history and its F4 layer rows (rebuilt by the pipeline)."""
    from . import layer

    layer.clear_document(doc_id)
    chunk_ids = [c["id"] for c in db.rows(db.select(db.chunks.c.id).where(db.chunks.c.document_id == doc_id))]
    if chunk_ids:
        db.execute(db.delete(db.revisions).where(db.revisions.c.chunk_id.in_(chunk_ids)))
    db.execute(db.delete(db.chunks).where(db.chunks.c.document_id == doc_id))


def _clear_derived(doc_id: str, reason: str, by: str = "system", role: str = "system") -> Dict[str, int]:
    """Remove everything derived from a document; its units are retired under R6."""
    _clear_chunks(doc_id)
    mem_ids = [m["id"] for m in db.rows(db.select(db.memories.c.id).where(db.memories.c.document_id == doc_id))]
    return rules.retire_units(mem_ids, reason, by, role)


def reprocess(user: Dict[str, Any], doc_id: str) -> Dict[str, Any]:
    doc = access.document(access.scope_of(user), doc_id)
    if not access.can_edit_document(access.scope_of(user), doc):
        raise HTTPException(403, "Only the owner or the programme manager can reprocess this document.")
    if not doc["raw_text"]:
        raise HTTPException(409, "The original text was not stored (the file failed to parse). Upload it again.")
    audit_event(user["username"], user["role"], "document.reprocess", doc["title"])
    # a large upload that stopped part-way picks up its saved chunks instead of starting again
    resume = doc["stage"] != "Ready" and has_saved_work(doc_id)
    progress = process(doc_id, None, user["username"], resume=resume)
    return {**db.one(db.select(db.documents).where(db.documents.c.id == doc_id)), "progress": progress}


def continue_processing(user: Dict[str, Any], doc_id: str) -> Dict[str, Any]:
    """The next slice of a large upload that paused (the web app calls this until the document is Ready)."""
    doc = access.document(access.scope_of(user), doc_id)
    if not access.can_edit_document(access.scope_of(user), doc):
        raise HTTPException(403, "Only the owner or the programme manager can continue this upload.")
    if doc["stage"] == "Ready":
        return {**doc, "progress": None}
    if not has_saved_work(doc_id):
        raise HTTPException(409, "This upload has no saved progress. Reprocess it instead.")
    progress = process(doc_id, None, user["username"], resume=True)
    return {**db.one(db.select(db.documents).where(db.documents.c.id == doc_id)), "progress": progress}


def delete_document(user: Dict[str, Any], doc_id: str) -> None:
    doc = access.document(access.scope_of(user), doc_id)
    if not access.can_edit_document(access.scope_of(user), doc):
        raise HTTPException(403, "Only the owner or the programme manager can delete this document.")
    _clear_derived(doc_id, f"document “{doc['title']}” deleted", user["username"], user["role"])
    db.execute(db.delete(db.cemetery).where(db.and_(db.cemetery.c.state != "published", db.cemetery.c.id.in_(
        db.select(db.proposals.c.target_id).where(db.proposals.c.source_id == doc_id)))))
    db.execute(db.delete(db.proposals).where(db.proposals.c.source_id == doc_id))
    _clear_work(doc_id)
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
        dim = get_settings().EMBEDDING_DIM
        vec, sig = hashing_embedding(f"{doc['title']} · {c['section']}\n{text}", dim), f"hashing-lexical:{dim}"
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


STALLED_MESSAGE = ("Processing stopped before it finished (the server's time limit was reached, it restarted, or the "
                   "page was closed during a large upload). Reprocess the document: it continues from the saved part. "
                   "If that is refused, delete it and upload the file again.")


def close_stalled(older_than_s: Optional[float] = None) -> int:
    """Mark uploads that stopped mid-processing as Failed, so they show the reason and can be retried.

    Ingestion runs inside the request. On Vercel a function is stopped after its time limit (60 s), and the
    document would otherwise stay "Processing" for ever with its run "RUNNING". SAMPLE documents are left
    alone: loading the SAMPLE data resumes them itself."""
    from datetime import timedelta

    if older_than_s is None:
        older_than_s = 300 if get_settings().on_vercel else 1800
    cutoff = db.iso(db.utc_now() - timedelta(seconds=older_than_s))
    d = db.documents.c
    stalled = db.rows(db.select(d.id, d.title, d.run_id).where(
        d.stage.in_(("Queued", "Processing")), d.created_at < cutoff, db.or_(d.sample.is_(False), d.sample.is_(None))))
    n = 0
    for doc in stalled:
        if doc["run_id"]:
            run = db.one(db.select(db.runs.c.started_at, db.runs.c.status).where(db.runs.c.id == doc["run_id"]))
            if run and (run["started_at"] or "") >= cutoff:
                continue  # its latest run (a reprocess, or the next slice of a large upload) is recent
            db.execute(db.update(db.runs).where(db.runs.c.id == doc["run_id"], db.runs.c.status.in_(("RUNNING", "PAUSED")))
                       .values(status="FAILED", ended_at=db.iso()))
        db.execute(db.update(db.documents).where(d.id == doc["id"], d.stage.in_(("Queued", "Processing")))
                   .values(stage="Failed", error=STALLED_MESSAGE))
        log("WARN", "pipeline", f"Marked stalled upload “{doc['title']}” as failed")
        n += 1
    return n
