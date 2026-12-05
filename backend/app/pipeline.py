"""Ingestion pipeline: every document is one tracked run with nine steps.

Upload → Parse/OCR → Translate → Extract → Ruleset → Embed → Index (HippoRAG) →
Evolve (proposals) → Review. The engine never edits the memory graph on its own:
evolution links and thin-evidence memories go to the Review queue for a person.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from . import db
from .analyzer import GemmaClient, analyze_document_dual_level
from .embeddings import EmbeddingAdapter, EmbeddingUnavailable, cosine_similarity
from .governance import audit_event, get_settings_values, log
from .hipporag import STOP, build_graph, extract_phrases
from .ingest import extract_document_content
from .models import PipelineStepStatus
from .ruleset import check_edge, validate_units
from .tracking import tracked
from .translator import LANGUAGE_LABELS, TranslatorAdapter

EVOLUTION_SYSTEM_PROMPT = """You maintain an incubation hub's institutional memory.
Compare a NEW memory with an EXISTING older one and decide whether the new one:
- "SUPERSEDES": replaces or updates the existing active DECISION;
- "INVALIDATES_CONSTRAINT": removes the blocker behind the existing REJECTED_DECISION, so it is worth revisiting;
- "SOLVES": solves the problem the existing memory describes;
- "NONE": no causal link.
Return strict JSON: {"relation": "SUPERSEDES|INVALIDATES_CONSTRAINT|SOLVES|NONE", "reasoning": "1-2 sentences naming the concrete change", "confidence": 0.0-1.0}
"""


def tokenize(text: str) -> Set[str]:
    return {t for t in re.findall(r"[a-z0-9\+\-_]{2,}", text.lower()) if t not in STOP}


def keyword_overlap(query: str, text: str) -> float:
    q = tokenize(query)
    if not q:
        return 0.0
    return min(1.0, len(q & tokenize(text)) / max(min(len(q), 8), 1))


def _status_from(step: PipelineStepStatus) -> str:
    return step.status


def _next_ref(prefix: str) -> str:
    n = db.count(db.proposals, db.proposals.c.ref.like(f"{prefix}-%"))
    return f"{prefix}-{1001 + n}"


def heuristic_evolution(new: Dict[str, Any], old: Dict[str, Any]) -> Optional[Tuple[str, str, float]]:
    new_text = f"{new['summary']} {new['rationale_or_constraint']}".lower()
    shared = tokenize(new_text) & tokenize(f"{old['summary']} {old['rationale_or_constraint']}")
    shared_ph = {p.lower() for p in new.get("phrases") or []} & {p.lower() for p in old.get("phrases") or []}
    strength = len(shared) + 2 * len(shared_ph)
    if old["memory_type"] == "REJECTED_DECISION" and new["memory_type"] in {"CONSTRAINT_CHANGE", "DECISION"}:
        cues = ["now ", "went live", "launched", "approved", "allowed", "lifted", "waived", "removed", "no longer",
                "eliminat", "resolv", "available", "sandbox", "unlocked", "reduced", "cut ", "instant", "automated"]
        if len(shared_ph) >= 1 and strength >= 3 and any(c in new_text for c in cues):
            return ("INVALIDATES_CONSTRAINT",
                    f"'{new['summary']}' removes the blocker behind the earlier rejection '{old['summary']}'.",
                    min(0.95, 0.55 + 0.05 * strength))
    if old["memory_type"] == "DECISION" and new["memory_type"] in {"DECISION", "CONSTRAINT_CHANGE"}:
        cues = ["migrated", "replaced", "switched", "supersede", "moving to", "moved to", "adopted", "instead of",
                "pivot", "now ", "went live", "eliminat", "automated", "dropped"]
        same_space = new["project_name"].lower() == old["project_name"].lower()
        if (same_space and strength >= 3) or (len(shared_ph) >= 2 and any(c in new_text for c in cues)):
            return ("SUPERSEDES", f"The newer {new['memory_type'].lower().replace('_', ' ')} '{new['summary']}' "
                                  f"updates the earlier decision '{old['summary']}'.", min(0.9, 0.5 + 0.05 * strength))
    if new["memory_type"] == "PROBLEM_SOLUTION" and old["memory_type"] in {"PROBLEM_SOLUTION", "REJECTED_DECISION"}:
        if strength >= 4 and any(c in new_text for c in ["fixed", "solved", "resolved", "mitigated"]):
            return ("SOLVES", f"'{new['summary']}' addresses the problem in '{old['summary']}'.",
                    min(0.85, 0.45 + 0.05 * strength))
    return None


def propose_evolution(new_memories: List[Dict[str, Any]], run_id: Optional[str]) -> List[Dict[str, Any]]:
    """Compare each new memory with older active memories; write review proposals, never edges."""
    s = get_settings_values()
    gemma = GemmaClient()
    use_llm = gemma.is_configured and s["llm_enabled"]
    actives = db.rows(db.select(db.memories).where(db.memories.c.status == "ACTIVE"))
    new_ids = {m["id"] for m in new_memories}
    open_pairs = {(p["source_memory_id"], p["target_memory_id"]) for p in db.rows(
        db.select(db.proposals.c.source_memory_id, db.proposals.c.target_memory_id)
        .where(db.proposals.c.kind == "evolution"))}
    created: List[Dict[str, Any]] = []
    for new in new_memories:
        for old in actives:
            if old["id"] in new_ids or old["memory_date"] > new["memory_date"]:
                continue
            if (new["id"], old["id"]) in open_pairs:
                continue
            sim = 0.0
            if new.get("embedding") and old.get("embedding") and new.get("embed_signature") == old.get("embed_signature"):
                sim = cosine_similarity(new["embedding"], old["embedding"])
            kw = keyword_overlap(f"{new['summary']} {new['rationale_or_constraint']}",
                                 f"{old['summary']} {old['rationale_or_constraint']}")
            shared_ph = {p.lower() for p in new.get("phrases") or []} & {p.lower() for p in old.get("phrases") or []}
            if sim < s["evolution_similarity"] and kw < s["evolution_keyword_overlap"] and len(shared_ph) < 2:
                continue
            relation, reasoning, conf, engine = None, "", 0.0, "heuristic"
            if use_llm:
                res = gemma.generate_json(EVOLUTION_SYSTEM_PROMPT, (
                    f"NEW ({new['memory_type']}, {new['project_name']}, {new['memory_date'][:10]}): {new['summary']} — "
                    f"{new['rationale_or_constraint']}\nEXISTING ({old['memory_type']}, {old['project_name']}, "
                    f"{old['memory_date'][:10]}): {old['summary']} — {old['rationale_or_constraint']}"))
                if res and res.get("relation") in {"SUPERSEDES", "INVALIDATES_CONSTRAINT", "SOLVES"}:
                    relation, reasoning = res["relation"], str(res.get("reasoning", "")).strip()
                    conf, engine = float(res.get("confidence", 0.75) or 0.75), "gemma"
            if relation is None:
                h = heuristic_evolution(new, old)
                if h:
                    relation, reasoning, conf = h
            if not relation:
                continue
            try:
                new_status = check_edge(relation, new, old)
            except ValueError:
                continue
            trigger = {"SUPERSEDES": "supersede", "INVALIDATES_CONSTRAINT": "invalidate", "SOLVES": "solves"}[relation]
            prop = {
                "id": db.new_id(), "ref": _next_ref("EV"), "kind": "evolution", "trigger": trigger,
                "source_memory_id": new["id"], "target_memory_id": old["id"], "relation_type": relation,
                "target_new_status": new_status, "reasoning": reasoning or f"{relation} proposed by the engine.",
                "score": round(max(sim, kw, conf) * 100, 1), "engine": engine, "state": "open",
                "created_at": db.iso(), "run_id": run_id,
            }
            db.insert_row(db.proposals, prop)
            open_pairs.add((new["id"], old["id"]))
            created.append(prop)
    return created


def _embed_memories(accepted: List[Dict[str, Any]], embedder: EmbeddingAdapter) -> Tuple[int, str]:
    failed, error = 0, ""
    for m in accepted:
        try:
            m["embedding"] = embedder.embed_text(f"{m['summary']}. {m['rationale_or_constraint']}")
            m["embed_signature"] = embedder.signature
        except EmbeddingUnavailable as exc:
            m["embedding"], m["embed_signature"] = None, ""
            failed, error = failed + 1, str(exc)
    return failed, error


def run_ingestion(*, title: str, project_name: str, team_name: str, author: str, doc_date: datetime,
                  filename: str, user: Dict[str, Any], file_bytes: Optional[bytes] = None,
                  text: Optional[str] = None, source_type: Optional[str] = None,
                  forced_units: Optional[list] = None, quiet: bool = False) -> Dict[str, Any]:
    s = get_settings_values()
    gemma = GemmaClient()
    embedder = EmbeddingAdapter()
    params = {
        "filename": filename, "space": project_name, "pod": team_name,
        "llm": gemma.settings.GEMMA_MODEL_NAME if (gemma.is_configured and s["llm_enabled"]) else "heuristic",
        "embedding": embedder.signature, "min_confidence": s["min_confidence"],
        "evolution_similarity": s["evolution_similarity"],
    }
    result: Dict[str, Any] = {"document": None, "memories": [], "rejections": [], "proposals": [], "entities": []}
    with tracked("ingestion", title, user["username"], params, {"space": project_name}) as run:
        result["run_id"] = run.id
        with run.step("Upload") as st:
            size = len(file_bytes) if file_bytes is not None else len((text or "").encode())
            st["detail"] = f"{filename} · {size:,} bytes"
            st["counts"] = {"bytes": size}

        with run.step("Parse / OCR") as st:
            content = extract_document_content(filename=filename, file_bytes=file_bytes,
                                               raw_text_override=text, explicit_source_type=source_type)
            st["status"], st["detail"] = content.ocr_step.status, content.ocr_step.detail
            st["counts"] = {"chars": len(content.raw_text)}
            if not content.raw_text.strip():
                st["status"] = "failed" if content.ocr_step.status != "unavailable" else "unavailable"
                raise ValueError(content.ocr_step.detail if content.ocr_step.status == "unavailable"
                                 else "No readable text found in this document.")

        with run.step("Translate") as st:
            if s["translator_enabled"]:
                trans = TranslatorAdapter().translate_to_english(content.raw_text)
            else:
                from .translator import _stub_translate_code_switched, detect_language
                lang = detect_language(content.raw_text)
                from .translator import TranslationResult
                trans = TranslationResult(lang, content.raw_text if lang == "en" else
                                          _stub_translate_code_switched(content.raw_text, lang),
                                          PipelineStepStatus(step="Translate", status="stubbed",
                                                             detail="Live translator switched off in Settings."))
            st["status"], st["detail"] = trans.step_status.status, trans.step_status.detail
            st["counts"] = {"language": trans.original_language}
            run.log_param("language", trans.original_language)

        doc = {
            "id": db.new_id(), "title": title.strip(), "source_type": content.source_type, "filename": filename,
            "project_name": project_name.strip(), "team_name": team_name.strip(), "author": author.strip() or "Program Team",
            "original_language": trans.original_language, "raw_text": content.raw_text,
            "translated_text": trans.translated_text, "doc_date": db.iso(doc_date), "created_at": db.iso(),
            "uploaded_by": user["username"], "run_id": run.id, "stage": "Extracting", "entities": [],
        }
        db.insert_row(db.documents, doc)
        result["document"] = doc

        with run.step("Extract") as st:
            if forced_units is not None:
                from .models import DualLevelExtractionResult
                from .analyzer import _heuristic_extract_entities
                extraction = DualLevelExtractionResult(entities=_heuristic_extract_entities(doc["translated_text"]),
                                                       knowledge_units=forced_units, analyzer_mode="curated")
                st["detail"] = f"{len(forced_units)} curated knowledge unit(s)."
            elif gemma.is_configured and s["llm_enabled"]:
                extraction, step = analyze_document_dual_level(doc["translated_text"], doc["title"],
                                                               doc["project_name"], doc["team_name"])
                st["status"], st["detail"] = step.status, step.detail
            else:
                from .analyzer import _heuristic_extract_entities, _heuristic_extract_units
                from .models import DualLevelExtractionResult
                extraction = DualLevelExtractionResult(
                    entities=_heuristic_extract_entities(doc["translated_text"]),
                    knowledge_units=_heuristic_extract_units(doc["translated_text"]), analyzer_mode="heuristic")
                st["status"] = "stubbed"
                st["detail"] = (f"No LLM in use; cue-based extraction found {len(extraction.knowledge_units)} "
                                f"candidate unit(s).")
            st["counts"] = {"entities": len(extraction.entities), "units": len(extraction.knowledge_units)}
            result["entities"] = [e.model_dump() for e in extraction.entities]
            run.log_param("extractor", extraction.analyzer_mode)

        with run.step("Ruleset") as st:
            accepted, rejections, enforced = validate_units(extraction.knowledge_units, doc)
            st["detail"] = f"{len(accepted)} accepted · {len(rejections)} rejected · rules {', '.join(r.split('_')[0] for r in enforced)}"
            st["counts"] = {"accepted": len(accepted), "rejected": len(rejections)}
            result["rejections"] = rejections

        with run.step("Embed") as st:
            failed, error = _embed_memories(accepted, embedder)
            if failed:
                st["status"] = "failed"
                st["detail"] = (f"{failed} of {len(accepted)} unit(s) not embedded — {error}. They are stored and "
                                f"searchable by phrase; re-index from Data when the embedding API answers.")
            else:
                st["status"] = "completed" if gemma.settings.embeddings_configured else "stubbed"
                st["detail"] = f"{len(accepted)} vector(s) · {embedder.signature}"
            st["counts"] = {"vectors": len(accepted) - failed, "failed": failed}

        with run.step("Index (HippoRAG)") as st:
            names = [e.name for e in extraction.entities]
            for m in accepted:
                m["phrases"] = extract_phrases(f"{m['summary']}. {m['rationale_or_constraint']}", names)
            db.insert_many(db.memories, accepted)
            g = build_graph(s["synonym_threshold"], force=True)
            st["detail"] = (f"{sum(len(m['phrases']) for m in accepted)} phrase mention(s); graph now "
                            f"{g.stats()['phrase_nodes']} phrases · {g.stats()['passage_nodes']} passages · "
                            f"{g.stats()['synonym_edges']} synonym edges")
            st["counts"] = g.stats()

        with run.step("Evolve") as st:
            proposals = propose_evolution(accepted, run.id)
            thin = [m for m in accepted if not m["verified"]]
            for m in thin:
                p = {"id": db.new_id(), "ref": _next_ref("TE"), "kind": "memory", "trigger": "thin_evidence",
                     "source_memory_id": m["id"], "target_memory_id": None, "relation_type": None,
                     "target_new_status": None, "score": round(m["confidence_score"] * 100, 1),
                     "reasoning": f"Extracted with confidence {m['confidence_score']:.2f}, below the "
                                  f"{s['verify_below_confidence']:.2f} needed to count as verified.",
                     "engine": params["llm"], "state": "open", "created_at": db.iso(), "run_id": run.id}
                db.insert_row(db.proposals, p)
                proposals.append(p)
            st["detail"] = (f"{sum(1 for p in proposals if p['kind'] == 'evolution')} evolution proposal(s), "
                            f"{len(thin)} thin-evidence memory(ies) — nothing changes until a person decides.")
            st["counts"] = {"proposals": len(proposals)}
            result["proposals"] = proposals

        with run.step("Review") as st:
            st["status"] = "completed" if not proposals else "skipped"
            st["detail"] = ("Nothing needs a person." if not proposals
                            else f"{len(proposals)} case(s) waiting in Review.")

        db.execute(db.update(db.documents).where(db.documents.c.id == doc["id"]).values(
            stage="Review" if proposals else "Completed", entities=result["entities"]))
        doc["stage"] = "Review" if proposals else "Completed"
        run.log_metrics({
            "chars": len(content.raw_text), "units_extracted": len(extraction.knowledge_units),
            "units_accepted": len(accepted), "units_rejected": len(rejections),
            "acceptance_rate": len(accepted) / max(len(extraction.knowledge_units), 1),
            "proposals": len(proposals), "entities": len(extraction.entities),
            "non_english": 0 if trans.original_language == "en" else 1,
        })
        for m in accepted:
            m.pop("embedding", None)
        result["memories"] = accepted

    if not quiet:
        audit_event(user["username"], user["role"], "Document ingested", doc["title"], "",
                    f"{len(result['memories'])} memories · {len(result['proposals'])} to review · "
                    f"{LANGUAGE_LABELS.get(doc['original_language'], doc['original_language'])}")
        log("INFO", "pipeline", f"Ingested '{doc['title']}' ({filename}) → {len(result['memories'])} memories")
    return result
