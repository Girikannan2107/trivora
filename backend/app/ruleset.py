"""Incubation Hub governance ruleset (R1–R6) applied to every extracted knowledge unit and edge."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

from . import db
from .governance import get_settings_values
from .models import ExtractedKnowledgeUnit

PLACEHOLDERS = {"n/a", "none", "tbd", "unknown", "no reason", "test", "na", "-", "nil"}

# relation -> (allowed source types, allowed target types, status the target moves to)
EDGE_POLICY: Dict[str, Tuple[Set[str], Set[str], Optional[str]]] = {
    "SUPERSEDES": ({"DECISION", "CONSTRAINT_CHANGE"}, {"DECISION"}, "SUPERSEDED"),
    "INVALIDATES_CONSTRAINT": ({"CONSTRAINT_CHANGE", "DECISION"}, {"REJECTED_DECISION"}, "REVOKED_CANDIDATE"),
    "SOLVES": ({"PROBLEM_SOLUTION", "DECISION", "CONSTRAINT_CHANGE"},
               {"PROBLEM_SOLUTION", "REJECTED_DECISION", "DECISION"}, None),
    "RELATED_TO": ({"DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"},
                   {"DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"}, None),
}


def policy() -> Dict[str, Any]:
    s = get_settings_values()
    return {
        "hub_domain": "Incubation Hub institutional memory",
        "thresholds": {k: s[k] for k in ("min_confidence", "min_summary_chars", "min_rationale_chars",
                                         "duplicate_jaccard", "verify_below_confidence")},
        "rules": [
            {"id": "R1_CONFIDENCE_GATE", "name": "Confidence gate",
             "description": f"Reject extracted units with confidence below {s['min_confidence']:.2f}."},
            {"id": "R2_PROVENANCE_STAMP", "name": "Provenance & date",
             "description": "Every memory carries its document, startup (space), mentor pod and a date not in the future."},
            {"id": "R3_RATIONALE_COMPLETENESS", "name": "Rationale required",
             "description": f"Summary ≥ {s['min_summary_chars']} chars and a concrete rationale / constraint ≥ "
                            f"{s['min_rationale_chars']} chars — no placeholders."},
            {"id": "R4_DEDUPLICATION", "name": "No duplicates",
             "description": f"Suppress near-duplicates in the document or the startup's memory "
                            f"(token Jaccard ≥ {s['duplicate_jaccard']:.2f})."},
            {"id": "R5_CAUSAL_LIFECYCLE", "name": "Typed, chronological edges",
             "description": "Only valid type pairs (e.g. INVALIDATES_CONSTRAINT only targets a REJECTED_DECISION); "
                            "never backwards in time; and only after a person confirms it in Review."},
            {"id": "R6_APPEND_ONLY", "name": "Nothing is deleted",
             "description": "Pitches, rejections and postmortems are never deleted — they change status through "
                            "confirmed edges, and every change is in the audit log."},
        ],
        "edge_policy": {k: {"sources": sorted(v[0]), "targets": sorted(v[1]), "target_status": v[2]}
                        for k, v in EDGE_POLICY.items()},
    }


def _tokens(text: str) -> Set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", text.lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def validate_units(units: List[ExtractedKnowledgeUnit], document: Dict[str, Any]
                   ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """Return (accepted memory rows without embeddings, rejections, enforced rule ids)."""
    s = get_settings_values()
    for key, label in (("id", "document id"), ("title", "title"), ("project_name", "startup / space"),
                       ("team_name", "mentor pod / track"), ("doc_date", "date")):
        if not str(document.get(key) or "").strip():
            raise ValueError(f"R2_PROVENANCE_STAMP: {label} is required.")
    mem_dt: datetime = db.parse_iso(document["doc_date"])
    if mem_dt > db.utc_now() + timedelta(days=1):
        raise ValueError("R2_PROVENANCE_STAMP: the document date is in the future.")

    prior = [f"{m['summary']} {m['rationale_or_constraint']}" for m in db.rows(
        db.select(db.memories.c.summary, db.memories.c.rationale_or_constraint)
        .where(db.func.lower(db.memories.c.project_name) == document["project_name"].strip().lower()))]

    accepted: List[Dict[str, Any]] = []
    rejections: List[Dict[str, Any]] = []
    enforced = {"R2_PROVENANCE_STAMP", "R6_APPEND_ONLY"}
    for u in units:
        summary = re.sub(r"\s+", " ", u.summary.strip())
        rationale = re.sub(r"\s+", " ", u.rationale_or_constraint.strip())
        enforced.add("R1_CONFIDENCE_GATE")
        if u.confidence_score < s["min_confidence"]:
            rejections.append({"rule_id": "R1_CONFIDENCE_GATE", "candidate_summary": summary[:160],
                               "confidence_score": u.confidence_score,
                               "reason": f"Confidence {u.confidence_score:.2f} is below {s['min_confidence']:.2f}."})
            continue
        enforced.add("R3_RATIONALE_COMPLETENESS")
        if (len(summary) < s["min_summary_chars"] or len(rationale) < s["min_rationale_chars"]
                or rationale.lower() in PLACEHOLDERS):
            rejections.append({"rule_id": "R3_RATIONALE_COMPLETENESS", "candidate_summary": summary[:160],
                               "confidence_score": u.confidence_score,
                               "reason": "No concrete rationale or constraint was stated" if not rationale
                               else f"Rationale too brief ({len(rationale)} chars) or a placeholder."})
            continue
        enforced.add("R4_DEDUPLICATION")
        blob = f"{summary} {rationale}"
        dup = any(jaccard(blob, f"{a['summary']} {a['rationale_or_constraint']}") >= s["duplicate_jaccard"]
                  for a in accepted) or any(jaccard(blob, p) >= max(s["duplicate_jaccard"], 0.94) for p in prior)
        if dup:
            rejections.append({"rule_id": "R4_DEDUPLICATION", "candidate_summary": summary[:160],
                               "confidence_score": u.confidence_score,
                               "reason": "A near-duplicate memory already exists for this startup."})
            continue
        accepted.append({
            "id": db.new_id(), "document_id": document["id"], "memory_type": u.memory_type,
            "summary": summary, "rationale_or_constraint": rationale, "status": "ACTIVE",
            "project_name": document["project_name"].strip(), "team_name": document["team_name"].strip(),
            "memory_date": db.iso(mem_dt), "confidence_score": round(float(u.confidence_score), 3),
            "verified": u.confidence_score >= s["verify_below_confidence"], "created_at": db.iso(),
        })
    return accepted, rejections, sorted(enforced)


def check_edge(relation: str, source: Dict[str, Any], target: Dict[str, Any]) -> Optional[str]:
    """R5: return the target's new status, or raise ValueError when the edge is not allowed."""
    if source["id"] == target["id"]:
        raise ValueError("R5_CAUSAL_LIFECYCLE: a memory cannot link to itself.")
    if relation not in EDGE_POLICY:
        raise ValueError(f"R5_CAUSAL_LIFECYCLE: unsupported relation '{relation}'.")
    src_ok, tgt_ok, new_status = EDGE_POLICY[relation]
    if source["memory_type"] not in src_ok:
        raise ValueError(f"R5_CAUSAL_LIFECYCLE: a {source['memory_type']} cannot originate {relation}.")
    if target["memory_type"] not in tgt_ok:
        raise ValueError(f"R5_CAUSAL_LIFECYCLE: {relation} cannot target a {target['memory_type']}.")
    if relation in {"SUPERSEDES", "INVALIDATES_CONSTRAINT"} and target["status"] != "ACTIVE":
        raise ValueError(f"R5_CAUSAL_LIFECYCLE: the target is already {target['status']}.")
    if source["memory_date"] < target["memory_date"]:
        raise ValueError("R5_CAUSAL_LIFECYCLE: the newer memory must be the source.")
    return new_status
