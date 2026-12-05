"""Deterministic Ruleset for Project Echo (backend/app/ruleset.py)."""

from __future__ import annotations

from datetime import datetime
from typing import List, Tuple

from .db import new_uuid, utc_now
from .models import EdgeRecord, ExtractedKnowledgeUnit, MemoryRecord, MemoryStatus, RelationType

MIN_CONFIDENCE_THRESHOLD = 0.70

ALLOWED_EDGE_TRANSITIONS: dict[RelationType, MemoryStatus | None] = {
    "SUPERSEDES": "SUPERSEDED",
    "INVALIDATES_CONSTRAINT": "REVOKED_CANDIDATE",
    "SOLVES": None,
    "RELATED_TO": None,
}


def validate_and_filter_units(
    units: List[ExtractedKnowledgeUnit],
    document_id: str,
    doc_title: str,
    project_name: str,
    team_name: str,
    memory_date: datetime,
) -> Tuple[List[MemoryRecord], int]:
    """
    Deterministic Ruleset:
    1. Filter out low-confidence extractions (confidence_score < 0.70).
    2. Enforce mandatory source citation IDs and date stamps on every memory unit.
    3. Enforce non-empty rationale_or_constraint and summary.
    """
    if not document_id or not doc_title:
        raise ValueError("Mandatory source citation (document_id and doc_title) is required.")
    if memory_date is None:
        raise ValueError("Mandatory memory_date timestamp is required.")

    accepted: List[MemoryRecord] = []
    filtered_count = 0

    for unit in units:
        if unit.confidence_score < MIN_CONFIDENCE_THRESHOLD:
            filtered_count += 1
            continue

        summary = unit.summary.strip()
        rationale = unit.rationale_or_constraint.strip()
        if not summary or not rationale:
            filtered_count += 1
            continue

        accepted.append(
            MemoryRecord(
                id=new_uuid(),
                document_id=document_id,
                memory_type=unit.memory_type,
                summary=summary,
                rationale_or_constraint=rationale,
                status="ACTIVE",
                project_name=project_name.strip(),
                team_name=team_name.strip(),
                memory_date=memory_date,
                confidence_score=round(float(unit.confidence_score), 3),
                embedding=None,
                doc_title=doc_title,
            )
        )

    return accepted, filtered_count


def build_immutable_edge(
    source_memory_id: str,
    target_memory_id: str,
    relation_type: RelationType,
    reasoning: str,
) -> Tuple[EdgeRecord, MemoryStatus | None]:
    """
    Prevent silent deletion: historical decisions can never be overwritten or deleted,
    only linked via immutable edges and explicit status transitions.
    """
    if source_memory_id == target_memory_id:
        raise ValueError("Self-referential memory edges are disallowed.")

    edge = EdgeRecord(
        id=new_uuid(),
        source_memory_id=source_memory_id,
        target_memory_id=target_memory_id,
        relation_type=relation_type,
        reasoning=reasoning.strip() or f"Automated {relation_type} link.",
        created_at=utc_now(),
    )
    target_new_status = ALLOWED_EDGE_TRANSITIONS.get(relation_type)
    return edge, target_new_status
