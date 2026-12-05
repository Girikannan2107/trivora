"""Grounded Q&A Chat + Faithfulness Evaluation (backend/app/rag_chat.py)."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

from .analyzer import GemmaClient
from .db import MemoryStore, get_store
from .embeddings import EmbeddingAdapter, cosine_similarity
from .mental_model import _keyword_overlap
from .models import AskRequest, AskResponse, CitationSource, EdgeRecord, MemoryRecord

QA_SYSTEM_PROMPT = """You are Project Echo's Grounded Institutional Memory Assistant.
Answer the user's question STRICTLY from the provided retrieved memories and their 1-hop evolution edges.
Rules:
1. Every factual claim MUST cite its source inline using the exact format [Doc Title, YYYY-MM-DD].
2. Explicitly trace historical evolution when edges exist (e.g., if a decision was SUPERSEDED or a REJECTED_DECISION became REVOKED_CANDIDATE via INVALIDATES_CONSTRAINT).
3. If the retrieved memories do not contain enough evidence to answer, state clearly what is missing—never invent facts outside the context.
"""


def _compute_grounding_score(
    answer: str,
    citations: List[CitationSource],
) -> Tuple[int, str]:
    """Compute a deterministic faithfulness / grounding score (0-100%) from citations & lexical support."""
    if not citations:
        return 0, "No supporting institutional memories were retrieved."

    # 1. Citation presence check: count how many retrieved doc titles are explicitly cited
    cited_titles = 0
    for cit in citations:
        if cit.doc_title in answer:
            cited_titles += 1

    citation_coverage = cited_titles / max(min(len(citations), 4), 1)

    # 2. Content overlap between answer sentences and retrieved evidence
    evidence_text = " ".join(f"{c.summary} {c.rationale_or_constraint} {c.project_name}" for c in citations).lower()
    evidence_tokens = set(re.findall(r"[a-z0-9\+\-_]{3,}", evidence_text))

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", answer) if len(s.strip()) > 15]
    if not sentences:
        return 70, "Short grounded response referencing retrieved evidence."

    supported_sentences = 0
    for sent in sentences:
        # Remove citation bracket text when checking claim tokens
        claim = re.sub(r"\[[^\]]+\]", "", sent).lower()
        claim_tokens = set(re.findall(r"[a-z0-9\+\-_]{3,}", claim))
        if not claim_tokens:
            supported_sentences += 1
            continue
        overlap_ratio = len(claim_tokens & evidence_tokens) / max(len(claim_tokens), 1)
        if overlap_ratio >= 0.28 or "[" in sent:
            supported_sentences += 1

    sentence_support = supported_sentences / len(sentences)
    avg_rel = sum(c.relevance for c in citations[:3]) / max(min(len(citations), 3), 1)

    raw_score = (0.45 * sentence_support + 0.35 * min(1.0, citation_coverage) + 0.20 * min(1.0, avg_rel + 0.2)) * 100
    score = max(0, min(100, int(round(raw_score))))
    explanation = (
        f"{supported_sentences}/{len(sentences)} answer statements verified against "
        f"{len(citations)} retrieved memory unit(s) ({cited_titles} source document citation(s) matched)."
    )
    return score, explanation


def _build_grounded_fallback_answer(
    question: str,
    citations: List[CitationSource],
    edge_summaries: List[str],
) -> str:
    """Construct a strict, citation-backed answer when Gemma 4 API is not configured."""
    if not citations:
        return (
            "I could not find relevant institutional memories matching that query in the current knowledge graph. "
            "Try ingesting architecture docs, postmortems, or transcripts related to this topic."
        )

    lines: List[str] = []
    primary = citations[0]
    lines.append(
        f"Based on institutional memory for **{primary.project_name}** ({primary.team_name}), "
        f"the primary record (`{primary.memory_type}`, status: `{primary.status}`) states: "
        f"{primary.summary} — {primary.rationale_or_constraint} [{primary.doc_title}, {primary.doc_date}]."
    )

    if len(citations) > 1:
        secondary_bullets = []
        for cit in citations[1:4]:
            hop_note = " (1-hop linked evolution)" if cit.hop_depth == 1 else ""
            secondary_bullets.append(
                f"- **{cit.project_name}** (`{cit.memory_type}` • `{cit.status}`{hop_note}): "
                f"{cit.summary}. Rationale/Constraint: {cit.rationale_or_constraint} "
                f"[{cit.doc_title}, {cit.doc_date}]."
            )
        lines.append("\nRelated context & historical evolution:\n" + "\n".join(secondary_bullets))

    if edge_summaries:
        lines.append("\nCausal timeline edges traversed:\n" + "\n".join(f"- {e}" for e in edge_summaries[:4]))

    return "\n".join(lines)


async def answer_grounded_question(
    req: AskRequest,
    store: Optional[MemoryStore] = None,
) -> AskResponse:
    """Multi-turn Q&A traversing 1-hop edges with strict [Doc Title, Date] citations & Grounding Score."""
    db = store or get_store()
    embedder = EmbeddingAdapter()

    # Combine recent user turn context for multi-turn retrieval
    recent_user_turns = [m.content for m in req.history[-4:] if m.role == "user"]
    retrieval_query = " ".join([*recent_user_turns, req.question]).strip()
    query_vec = await embedder.embed_text(retrieval_query)

    all_memories = await db.list_memories()
    if req.project_filter:
        filtered = [m for m in all_memories if m.project_name.lower() == req.project_filter.lower()]
        candidate_pool = filtered if filtered else all_memories
    else:
        candidate_pool = all_memories

    docs_by_id = {d.id: d for d in await db.list_documents()}
    all_edges = await db.list_edges()
    mem_by_id: Dict[str, MemoryRecord] = {m.id: m for m in all_memories}

    scored: List[Tuple[float, MemoryRecord]] = []
    for mem in candidate_pool:
        vec_sim = cosine_similarity(query_vec, mem.embedding) if mem.embedding else 0.0
        kw = _keyword_overlap(retrieval_query, mem)
        score = 0.65 * max(0.0, vec_sim) + 0.35 * kw
        if score >= 0.20 or kw >= 0.25:
            scored.append((round(score, 4), mem))

    scored.sort(key=lambda x: x[0], reverse=True)
    seed_hits = scored[:4]

    # Traverse 1-hop edges from top hits
    citations_map: Dict[str, CitationSource] = {}
    edge_summaries: List[str] = []
    traversed_edges: Set[str] = set()

    def _to_citation(mem: MemoryRecord, rel: float, hop: int) -> CitationSource:
        doc = docs_by_id.get(mem.document_id)
        doc_title = doc.title if doc else (mem.doc_title or "Unknown Document")
        return CitationSource(
            memory_id=mem.id,
            document_id=mem.document_id,
            doc_title=doc_title,
            doc_date=mem.memory_date.strftime("%Y-%m-%d"),
            project_name=mem.project_name,
            team_name=mem.team_name,
            memory_type=mem.memory_type,
            status=mem.status,
            summary=mem.summary,
            rationale_or_constraint=mem.rationale_or_constraint,
            relevance=rel,
            hop_depth=hop,
        )

    for rel_score, mem in seed_hits:
        citations_map[mem.id] = _to_citation(mem, rel_score, hop=0)

    for _, mem in seed_hits:
        for edge in all_edges:
            if edge.source_memory_id == mem.id or edge.target_memory_id == mem.id:
                traversed_edges.add(edge.id)
                other_id = edge.target_memory_id if edge.source_memory_id == mem.id else edge.source_memory_id
                other = mem_by_id.get(other_id)
                src_mem = mem_by_id.get(edge.source_memory_id)
                tgt_mem = mem_by_id.get(edge.target_memory_id)
                if src_mem and tgt_mem:
                    src_doc = docs_by_id.get(src_mem.document_id)
                    tgt_doc = docs_by_id.get(tgt_mem.document_id)
                    src_title = src_doc.title if src_doc else "Unknown"
                    tgt_title = tgt_doc.title if tgt_doc else "Unknown"
                    edge_summaries.append(
                        f"[{src_title}, {src_mem.memory_date.strftime('%Y-%m-%d')}] "
                        f"({edge.relation_type}) -> [{tgt_title}, {tgt_mem.memory_date.strftime('%Y-%m-%d')}]: "
                        f"{edge.reasoning}"
                    )
                if other and other.id not in citations_map:
                    citations_map[other.id] = _to_citation(other, rel=0.75, hop=1)

    citations = list(citations_map.values())

    gemma = GemmaClient()
    answer: Optional[str] = None
    if gemma.is_configured and citations:
        context_blocks = [
            (
                f"- [{c.doc_title}, {c.doc_date}] (Project: {c.project_name}, Team: {c.team_name}, "
                f"Type: {c.memory_type}, Status: {c.status}, Hop: {c.hop_depth})\n"
                f"  Summary: {c.summary}\n  Rationale/Constraint: {c.rationale_or_constraint}"
            )
            for c in citations
        ]
        history_text = "\n".join(f"{m.role.upper()}: {m.content}" for m in req.history[-6:])
        user_prompt = (
            f"CONVERSATION HISTORY:\n{history_text or 'None'}\n\n"
            f"RETRIEVED MEMORIES (with 1-hop graph context):\n" + "\n".join(context_blocks) + "\n\n"
            f"1-HOP EVOLUTION EDGES:\n" + ("\n".join(edge_summaries) or "None") + "\n\n"
            f"CURRENT QUESTION: {req.question}"
        )
        answer = await gemma.generate_text(QA_SYSTEM_PROMPT, user_prompt, json_mode=False)

    if not answer:
        answer = _build_grounded_fallback_answer(req.question, citations, edge_summaries)

    grounding_score, grounding_explanation = _compute_grounding_score(answer, citations)

    return AskResponse(
        answer=answer,
        grounding_score=grounding_score,
        grounding_explanation=grounding_explanation,
        citations=citations,
        traversed_edges_count=len(traversed_edges),
    )
