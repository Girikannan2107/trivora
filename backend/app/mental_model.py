"""Self-Updating Mental Model & Proactive Institutional Déjà Vu Engine (backend/app/mental_model.py)."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

from .analyzer import GemmaClient
from .db import MemoryStore, get_store
from .embeddings import EmbeddingAdapter
from .models import (
    DejaVuAlertCard,
    DejaVuEvolutionItem,
    DejaVuResponse,
    EdgeRecord,
    MemoryRecord,
    MentalModelUpdate,
    PipelineStepStatus,
    RelationType,
)
from .ruleset import build_immutable_edge

EVOLUTION_SYSTEM_PROMPT = """You are Project Echo's Self-Updating Mental Model Evaluator.
Compare a NEW organizational memory against an EXISTING historical memory.
Determine if the new memory:
1. "SUPERSEDES": Replaces or updates an existing active DECISION.
2. "INVALIDATES_CONSTRAINT": Removes or resolves the technical blocker/constraint behind a past REJECTED_DECISION (so it should become REVOKED_CANDIDATE).
3. "SOLVES": Solves a reported problem.
4. "NONE": No causal evolution link.

Return STRICT JSON:
{
  "relation": "SUPERSEDES | INVALIDATES_CONSTRAINT | SOLVES | NONE",
  "reasoning": "1-2 sentence explanation referencing the concrete technical change"
}
"""

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "because", "when",
    "what", "have", "has", "was", "were", "are", "our", "team", "use", "using",
    "we", "need", "want", "should", "can", "not", "all", "new", "for", "now",
}


def _tokenize(text: str) -> Set[str]:
    return {
        tok
        for tok in re.findall(r"[a-z0-9\+\-_]{2,}", text.lower())
        if tok not in STOPWORDS
    }


def _keyword_overlap(query_text: str, memory: MemoryRecord) -> float:
    q_tokens = _tokenize(query_text)
    if not q_tokens:
        return 0.0
    m_tokens = _tokenize(f"{memory.summary} {memory.rationale_or_constraint} {memory.project_name}")
    if not m_tokens:
        return 0.0
    inter = len(q_tokens & m_tokens)
    # Jaccard-like recall-weighted overlap normalized to [0, 1]
    return min(1.0, inter / max(min(len(q_tokens), 8), 1))


def _heuristic_evaluate_evolution(
    new_mem: MemoryRecord,
    old_mem: MemoryRecord,
) -> Optional[Tuple[RelationType, str]]:
    """Deterministic evaluator when Gemma 4 API key is not configured."""
    if new_mem.id == old_mem.id:
        return None

    new_text = f"{new_mem.summary} {new_mem.rationale_or_constraint}".lower()
    old_text = f"{old_mem.summary} {old_mem.rationale_or_constraint}".lower()

    new_tokens = _tokenize(new_text)
    old_tokens = _tokenize(old_text)
    shared = new_tokens & old_tokens

    # Case 1: New CONSTRAINT_CHANGE removes the blocker behind an older REJECTED_DECISION
    if old_mem.memory_type == "REJECTED_DECISION" and old_mem.status == "ACTIVE":
        invalidation_cues = [
            "offload", "streaming", "eliminat", "remov", "solv", "no longer",
            "decoupl", "migrat", "now supports", "resolv", "pipeline",
            "sandbox", "went live", "approved", "waived", "automated", "cut",
        ]
        if len(shared) >= 2 and any(cue in new_text for cue in invalidation_cues):
            return (
                "INVALIDATES_CONSTRAINT",
                f"New constraint change ('{new_mem.summary}') removes the original blocker behind '{old_mem.summary}'.",
            )

    # Case 2: New DECISION or CONSTRAINT_CHANGE supersedes an older ACTIVE DECISION on overlapping domain
    if old_mem.memory_type == "DECISION" and old_mem.status == "ACTIVE":
        supersede_cues = [
            "migrated", "replaced", "switched", "supersedes", "moving to", "adopted",
            "instead of", "sandbox", "went live", "eliminat", "automated",
        ]
        if len(shared) >= 2 and (
            new_mem.project_name == old_mem.project_name or any(cue in new_text for cue in supersede_cues)
        ):
            return (
                "SUPERSEDES",
                f"New {new_mem.memory_type.lower()} updates prior active decision '{old_mem.summary}'.",
            )

    return None


async def update_mental_model_on_ingest(
    new_memories: List[MemoryRecord],
    store: Optional[MemoryStore] = None,
) -> tuple[List[MentalModelUpdate], PipelineStepStatus]:
    """
    Trigger 1 (Self-Updating Mental Model):
    When a new DECISION or CONSTRAINT_CHANGE is ingested, query pgvector (> 0.72),
    evaluate with Gemma 4, and append SUPERSEDES / INVALIDATES_CONSTRAINT edges.
    """
    db = store or get_store()
    gemma = GemmaClient()
    updates: List[MentalModelUpdate] = []

    for new_mem in new_memories:
        if new_mem.memory_type not in {"DECISION", "CONSTRAINT_CHANGE"}:
            continue
        if not new_mem.embedding:
            continue

        candidates = await db.match_memories(
            query_embedding=new_mem.embedding,
            match_threshold=0.72,
            match_count=10,
        )

        # Supplement with high keyword-overlap active memories so constraint invalidations
        # are still caught when deterministic stub embeddings are active.
        all_mems = await db.list_memories()
        cand_ids = {c.id for c in candidates}
        for m in all_mems:
            if m.id != new_mem.id and m.id not in cand_ids and m.status == "ACTIVE":
                kw = _keyword_overlap(f"{new_mem.summary} {new_mem.rationale_or_constraint}", m)
                if kw >= 0.40:
                    candidates.append(m.model_copy(update={"similarity": round(max(0.73, kw), 4)}))

        for old_mem in candidates:
            if old_mem.id == new_mem.id or old_mem.memory_date > new_mem.memory_date:
                continue
            if old_mem.status != "ACTIVE":
                continue

            relation: Optional[RelationType] = None
            reasoning = ""

            if gemma.is_configured:
                prompt = (
                    f"NEW MEMORY ({new_mem.memory_type}, {new_mem.project_name}, {new_mem.memory_date.date()}):\n"
                    f"Summary: {new_mem.summary}\nRationale/Constraint: {new_mem.rationale_or_constraint}\n\n"
                    f"EXISTING MEMORY ({old_mem.memory_type}, {old_mem.project_name}, {old_mem.memory_date.date()}):\n"
                    f"Summary: {old_mem.summary}\nRationale/Constraint: {old_mem.rationale_or_constraint}"
                )
                res = await gemma.generate_json(EVOLUTION_SYSTEM_PROMPT, prompt)
                if res and res.get("relation") in {"SUPERSEDES", "INVALIDATES_CONSTRAINT", "SOLVES"}:
                    relation = res["relation"]
                    reasoning = str(res.get("reasoning", "")).strip()

            if relation is None:
                heuristic = _heuristic_evaluate_evolution(new_mem, old_mem)
                if heuristic:
                    relation, reasoning = heuristic

            if relation:
                try:
                    edge, target_status = build_immutable_edge(
                        source_memory_id=new_mem.id,
                        target_memory_id=old_mem.id,
                        relation_type=relation,
                        reasoning=reasoning,
                        source_memory=new_mem,
                        target_memory=old_mem,
                    )
                except ValueError:
                    # Rule R5 rejected invalid source/target or chronological edge transition
                    continue
                await db.insert_edge(edge)
                if target_status:
                    await db.update_memory_status(old_mem.id, target_status)

                updates.append(
                    MentalModelUpdate(
                        new_memory_id=new_mem.id,
                        target_memory_id=old_mem.id,
                        relation_type=relation,
                        target_new_status=target_status,
                        reasoning=edge.reasoning,
                        similarity=float(old_mem.similarity or 0.75),
                    )
                )

    step = PipelineStepStatus(
        step="Mental Model Updated",
        status="completed",
        detail=(
            f"Created {len(updates)} knowledge evolution edge(s) across historical memories."
            if updates
            else "No prior decisions superseded or invalidated by this artifact."
        ),
    )
    return updates, step


async def detect_deja_vu(
    query_text: str,
    current_project: str = "Current Initiative",
    top_k: int = 5,
    store: Optional[MemoryStore] = None,
) -> DejaVuResponse:
    """
    Trigger 2 (Proactive Institutional Déjà Vu Radar):
    Hybrid score = 0.6 * pgvector_similarity + 0.25 * keyword_overlap + 0.15 * graph_edge_boost
    Searches across ALL projects and reconstructs what changed since.
    """
    db = store or get_store()
    embedder = EmbeddingAdapter()
    query_vec = await embedder.embed_text(query_text)

    # Pull broad semantic candidates from pgvector, then also evaluate all memories for hybrid scoring
    vector_candidates = await db.match_memories(query_vec, match_threshold=0.15, match_count=25)
    sim_by_id: Dict[str, float] = {m.id: float(m.similarity or 0.0) for m in vector_candidates}

    all_memories = await db.list_memories()
    mem_by_id: Dict[str, MemoryRecord] = {m.id: m for m in all_memories}
    all_edges = await db.list_edges()
    docs_by_id = {d.id: d for d in await db.list_documents()}

    edges_by_mem: Dict[str, List[EdgeRecord]] = {}
    for edge in all_edges:
        edges_by_mem.setdefault(edge.source_memory_id, []).append(edge)
        edges_by_mem.setdefault(edge.target_memory_id, []).append(edge)

    scored_items: List[Tuple[float, Dict[str, float], MemoryRecord]] = []
    for mem in all_memories:
        vec_sim = sim_by_id.get(mem.id, 0.0)
        if vec_sim == 0.0 and mem.embedding:
            from .embeddings import cosine_similarity

            vec_sim = max(0.0, cosine_similarity(query_vec, mem.embedding))

        kw_score = _keyword_overlap(query_text, mem)
        connected = edges_by_mem.get(mem.id, [])
        # Graph edge boost rewards memories with rich causal evolution (up to 1.0)
        edge_boost = min(1.0, len(connected) * 0.5) if connected else 0.0

        hybrid_score = (0.60 * vec_sim) + (0.25 * kw_score) + (0.15 * edge_boost)
        if hybrid_score >= 0.28 or kw_score >= 0.30:
            scored_items.append(
                (
                    round(hybrid_score, 4),
                    {
                        "pgvector_similarity": round(vec_sim, 4),
                        "keyword_overlap": round(kw_score, 4),
                        "graph_edge_boost": round(edge_boost, 4),
                    },
                    mem,
                )
            )

    scored_items.sort(key=lambda item: item[0], reverse=True)
    top_items = scored_items[:top_k]

    alerts: List[DejaVuAlertCard] = []
    referenced_docs: Set[str] = set()
    referenced_projects: Set[str] = set()

    for score, breakdown, mem in top_items:
        doc = docs_by_id.get(mem.document_id)
        doc_title = doc.title if doc else (mem.doc_title or "Unknown Document")
        orig_lang = doc.original_language if doc else (mem.original_language or "en")
        referenced_docs.add(mem.document_id)
        referenced_projects.add(mem.project_name)

        # Build evolution chain from edges
        evolution_items: List[DejaVuEvolutionItem] = []
        changed_notes: List[str] = []

        for edge in edges_by_mem.get(mem.id, []):
            is_target = edge.target_memory_id == mem.id
            other_id = edge.source_memory_id if is_target else edge.target_memory_id
            other = mem_by_id.get(other_id)
            if not other:
                continue
            other_doc = docs_by_id.get(other.document_id)
            other_doc_title = other_doc.title if other_doc else "Unknown Document"
            referenced_docs.add(other.document_id)
            referenced_projects.add(other.project_name)

            evolution_items.append(
                DejaVuEvolutionItem(
                    edge_id=edge.id,
                    relation_type=edge.relation_type,
                    reasoning=edge.reasoning,
                    related_memory_id=other.id,
                    related_summary=other.summary,
                    related_project=other.project_name,
                    related_team=other.team_name,
                    related_date=other.memory_date,
                    related_doc_title=other_doc_title,
                )
            )

            if is_target and edge.relation_type == "INVALIDATES_CONSTRAINT":
                changed_notes.append(
                    f"[{other.memory_date.strftime('%Y-%m-%d')} • {other.project_name}] "
                    f"{other.summary} — {edge.reasoning}"
                )
            elif is_target and edge.relation_type == "SUPERSEDES":
                changed_notes.append(
                    f"Superseded on {other.memory_date.strftime('%Y-%m-%d')} by {other.team_name}: "
                    f"{other.summary} ({edge.reasoning})"
                )
            else:
                changed_notes.append(
                    f"Connected ({edge.relation_type}): {other.summary} [{other.project_name}]"
                )

        if mem.status == "REVOKED_CANDIDATE":
            what_changed = (
                " ".join(changed_notes)
                if changed_notes
                else "A subsequent constraint change invalidated the original blocker."
            )
            action = (
                "Reconsider this previously rejected option: the original technical constraint has been eliminated."
            )
        elif mem.status == "SUPERSEDED":
            what_changed = " ".join(changed_notes) if changed_notes else "Replaced by a newer architectural decision."
            action = "Align with the superseding architecture rather than repeating the deprecated approach."
        elif mem.memory_type == "PROBLEM_SOLUTION":
            what_changed = (
                " ".join(changed_notes)
                if changed_notes
                else "No breaking constraint changes since this fix was documented."
            )
            action = "Reuse this proven mitigation/solution from the sister team before re-investigating from scratch."
        else:
            what_changed = (
                " ".join(changed_notes)
                if changed_notes
                else "Still ACTIVE with no superseding or invalidating constraint changes recorded."
            )
            action = "Account for this active institutional decision and its constraints in your current design."

        alerts.append(
            DejaVuAlertCard(
                memory_id=mem.id,
                memory_type=mem.memory_type,
                status=mem.status,
                past_match=mem.summary,
                past_project=mem.project_name,
                past_team=mem.team_name,
                past_date=mem.memory_date,
                why_it_happened_then=mem.rationale_or_constraint,
                what_has_changed_since=what_changed,
                recommended_action=action,
                evolution_edges=evolution_items,
                relevance_score=score,
                score_breakdown=breakdown,
                source_doc_id=mem.document_id,
                source_doc_title=doc_title,
                original_language=orig_lang,
            )
        )

    top_score = alerts[0].relevance_score if alerts else 0.0
    return DejaVuResponse(
        query_text=query_text,
        current_project=current_project,
        deja_vu_detected=bool(alerts and top_score >= 0.35),
        alerts=alerts,
        documents_referenced_count=len(referenced_docs),
        projects_referenced_count=len(referenced_projects),
        top_relevance_score=top_score,
    )
