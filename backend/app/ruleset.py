"""Deterministic Incubation Hub Governance Ruleset (backend/app/ruleset.py)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from .db import new_uuid, utc_now
from .models import (
    EdgeRecord,
    ExtractedKnowledgeUnit,
    MemoryRecord,
    MemoryStatus,
    MemoryType,
    RelationType,
    RulesetAuditResult,
    RulesetRejection,
)

MIN_CONFIDENCE_THRESHOLD = 0.70
MIN_SUMMARY_LENGTH = 12
MIN_RATIONALE_LENGTH = 20
DUPLICATE_SIMILARITY_THRESHOLD = 0.88

GENERIC_PLACEHOLDERS = {
    "n/a",
    "none",
    "tbd",
    "unknown",
    "no reason",
    "test",
    "na",
}

# Directed causal lifecycle rules:
# relation_type -> (allowed_source_types, allowed_target_types, target_new_status)
EDGE_POLICY: Dict[RelationType, Tuple[Set[MemoryType], Set[MemoryType], Optional[MemoryStatus]]] = {
    "SUPERSEDES": (
        {"DECISION", "CONSTRAINT_CHANGE"},
        {"DECISION"},
        "SUPERSEDED",
    ),
    "INVALIDATES_CONSTRAINT": (
        {"CONSTRAINT_CHANGE", "DECISION"},
        {"REJECTED_DECISION"},
        "REVOKED_CANDIDATE",
    ),
    "SOLVES": (
        {"PROBLEM_SOLUTION", "DECISION", "CONSTRAINT_CHANGE"},
        {"PROBLEM_SOLUTION", "REJECTED_DECISION", "DECISION"},
        None,
    ),
    "RELATED_TO": (
        {"DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"},
        {"DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"},
        None,
    ),
}

ALLOWED_EDGE_TRANSITIONS: Dict[RelationType, Optional[MemoryStatus]] = {
    rel: cfg[2] for rel, cfg in EDGE_POLICY.items()
}


def get_ruleset_policy() -> Dict[str, Any]:
    """Return human-readable & machine-readable Incubation Hub governance rules."""
    return {
        "hub_domain": "Incubation Hub Institutional Memory",
        "min_confidence_score": MIN_CONFIDENCE_THRESHOLD,
        "min_summary_chars": MIN_SUMMARY_LENGTH,
        "min_rationale_chars": MIN_RATIONALE_LENGTH,
        "duplicate_jaccard_threshold": DUPLICATE_SIMILARITY_THRESHOLD,
        "rules": [
            {
                "id": "R1_CONFIDENCE_GATE",
                "name": "Confidence Threshold Gate",
                "description": f"Reject extracted startup/mentor units with confidence_score < {MIN_CONFIDENCE_THRESHOLD:.2f}.",
            },
            {
                "id": "R2_PROVENANCE_STAMP",
                "name": "Mandatory Provenance & Temporal Stamping",
                "description": "Require document_id, doc_title, startup/venture name, mentor track/pod, and non-future memory_date.",
            },
            {
                "id": "R3_RATIONALE_COMPLETENESS",
                "name": "Explicit Rationale / Constraint Gate",
                "description": f"Require summary >= {MIN_SUMMARY_LENGTH} chars and concrete rationale_or_constraint >= {MIN_RATIONALE_LENGTH} chars (no placeholders).",
            },
            {
                "id": "R4_DEDUPLICATION",
                "name": "Intra-Document Deduplication",
                "description": f"Suppress near-duplicate memories within the same artifact (token Jaccard >= {DUPLICATE_SIMILARITY_THRESHOLD:.2f}).",
            },
            {
                "id": "R5_CAUSAL_LIFECYCLE",
                "name": "Typed & Chronological Edge Governance",
                "description": "Enforce valid source/target memory types (e.g., INVALIDATES_CONSTRAINT only revokes REJECTED_DECISION) and prevent reverse-time edges.",
            },
            {
                "id": "R6_APPEND_ONLY_IMMUTABILITY",
                "name": "Zero Silent Deletion",
                "description": "Historical startup pitches, rejections, and postmortems are never deleted—only transitioned via immutable edges.",
            },
        ],
    }


def _norm_tokens(text: str) -> Set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", text.lower()))


def _jaccard(a: str, b: str) -> float:
    ta, tb = _norm_tokens(a), _norm_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def validate_and_filter_units(
    units: List[ExtractedKnowledgeUnit],
    document_id: str,
    doc_title: str,
    project_name: str,
    team_name: str,
    memory_date: datetime,
    existing_memories: Optional[List[MemoryRecord]] = None,
) -> Tuple[List[MemoryRecord], int, RulesetAuditResult]:
    """
    Validate extracted knowledge units against the Incubation Hub Ruleset (R1-R4).
    Returns (accepted_memories, filtered_count, detailed_audit_result).
    """
    # Rule R2: Mandatory provenance & temporal stamp check
    if not document_id or not doc_title or not doc_title.strip():
        raise ValueError("R2_PROVENANCE_STAMP: Mandatory document_id and doc_title are required.")
    if not project_name or not project_name.strip():
        raise ValueError("R2_PROVENANCE_STAMP: Startup / Venture (project_name) is required.")
    if not team_name or not team_name.strip():
        raise ValueError("R2_PROVENANCE_STAMP: Track / Mentor Pod (team_name) is required.")
    if memory_date is None:
        raise ValueError("R2_PROVENANCE_STAMP: Mandatory memory_date timestamp is required.")

    now_utc = utc_now()
    mem_dt = memory_date if memory_date.tzinfo else memory_date.replace(tzinfo=timezone.utc)
    if mem_dt > now_utc + timedelta(days=1):
        raise ValueError("R2_PROVENANCE_STAMP: memory_date cannot be more than 24 hours in the future.")

    accepted: List[MemoryRecord] = []
    rejections: List[RulesetRejection] = []
    enforced_rules: Set[str] = {"R2_PROVENANCE_STAMP", "R6_APPEND_ONLY_IMMUTABILITY"}

    prior_texts = [
        f"{m.summary} {m.rationale_or_constraint}"
        for m in (existing_memories or [])
        if m.project_name.lower() == project_name.strip().lower()
    ]

    for unit in units:
        summary = re.sub(r"\s+", " ", unit.summary.strip())
        rationale = re.sub(r"\s+", " ", unit.rationale_or_constraint.strip())

        # Rule R1: Confidence threshold
        if unit.confidence_score < MIN_CONFIDENCE_THRESHOLD:
            enforced_rules.add("R1_CONFIDENCE_GATE")
            rejections.append(
                RulesetRejection(
                    rule_id="R1_CONFIDENCE_GATE",
                    reason=f"Confidence {unit.confidence_score:.2f} is below minimum {MIN_CONFIDENCE_THRESHOLD:.2f}.",
                    candidate_summary=summary[:120] or "(empty)",
                    confidence_score=float(unit.confidence_score),
                )
            )
            continue

        # Rule R3: Rationale & summary completeness
        if (
            len(summary) < MIN_SUMMARY_LENGTH
            or len(rationale) < MIN_RATIONALE_LENGTH
            or rationale.lower() in GENERIC_PLACEHOLDERS
        ):
            enforced_rules.add("R3_RATIONALE_COMPLETENESS")
            rejections.append(
                RulesetRejection(
                    rule_id="R3_RATIONALE_COMPLETENESS",
                    reason="Summary or rationale/constraint is missing, too brief, or uses placeholder text.",
                    candidate_summary=summary[:120] or "(empty)",
                    confidence_score=float(unit.confidence_score),
                )
            )
            continue

        # Rule R4: Intra-document & same-startup deduplication
        candidate_blob = f"{summary} {rationale}"
        is_dup = any(_jaccard(candidate_blob, f"{m.summary} {m.rationale_or_constraint}") >= DUPLICATE_SIMILARITY_THRESHOLD for m in accepted)
        if not is_dup:
            is_dup = any(_jaccard(candidate_blob, prev) >= 0.94 for prev in prior_texts)

        if is_dup:
            enforced_rules.add("R4_DEDUPLICATION")
            rejections.append(
                RulesetRejection(
                    rule_id="R4_DEDUPLICATION",
                    reason="Near-duplicate institutional memory already exists for this startup/artifact.",
                    candidate_summary=summary[:120],
                    confidence_score=float(unit.confidence_score),
                )
            )
            continue

        enforced_rules.add("R1_CONFIDENCE_GATE")
        enforced_rules.add("R3_RATIONALE_COMPLETENESS")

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
                memory_date=mem_dt,
                confidence_score=round(float(unit.confidence_score), 3),
                embedding=None,
                doc_title=doc_title.strip(),
            )
        )

    audit = RulesetAuditResult(
        accepted_count=len(accepted),
        rejected_count=len(rejections),
        rejections=rejections,
        enforced_rules=sorted(enforced_rules),
    )
    return accepted, len(rejections), audit


def build_immutable_edge(
    source_memory_id: str,
    target_memory_id: str,
    relation_type: RelationType,
    reasoning: str,
    source_memory: Optional[MemoryRecord] = None,
    target_memory: Optional[MemoryRecord] = None,
) -> Tuple[EdgeRecord, Optional[MemoryStatus]]:
    """
    Rule R5 & R6:
    Enforce typed causal lifecycle transitions, chronological consistency,
    and append-only immutability (no silent deletion or overwrite).
    """
    if source_memory_id == target_memory_id:
        raise ValueError("R5_CAUSAL_LIFECYCLE: Self-referential memory edges are disallowed.")

    if relation_type not in EDGE_POLICY:
        raise ValueError(f"R5_CAUSAL_LIFECYCLE: Unsupported relation_type '{relation_type}'.")

    allowed_src, allowed_tgt, target_new_status = EDGE_POLICY[relation_type]

    if source_memory is not None and source_memory.memory_type not in allowed_src:
        raise ValueError(
            f"R5_CAUSAL_LIFECYCLE: '{source_memory.memory_type}' cannot originate a '{relation_type}' edge."
        )
    if target_memory is not None:
        if target_memory.memory_type not in allowed_tgt:
            raise ValueError(
                f"R5_CAUSAL_LIFECYCLE: '{relation_type}' cannot target a '{target_memory.memory_type}' memory."
            )
        if target_memory.status != "ACTIVE" and relation_type in {"SUPERSEDES", "INVALIDATES_CONSTRAINT"}:
            raise ValueError(
                f"R5_CAUSAL_LIFECYCLE: Target memory is already '{target_memory.status}'."
            )
        if source_memory is not None and source_memory.memory_date < target_memory.memory_date:
            raise ValueError(
                "R5_CAUSAL_LIFECYCLE: Newer edge source cannot precede target memory chronologically."
            )

    clean_reasoning = reasoning.strip()
    if len(clean_reasoning) < 12:
        clean_reasoning = f"Automated {relation_type} transition validated under Incubation Hub Ruleset R5."

    edge = EdgeRecord(
        id=new_uuid(),
        source_memory_id=source_memory_id,
        target_memory_id=target_memory_id,
        relation_type=relation_type,
        reasoning=clean_reasoning,
        created_at=utc_now(),
    )
    return edge, target_new_status
