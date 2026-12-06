"""Rules engine R1–R6: the Incubation Hub ruleset, applied by the ingestion pipeline and the Review Inbox.

The rules come from TRIVORA's original ``ruleset.py`` and are adapted to Echo's data model. Each
adaptation is written next to its rule, because Echo's own rules (CLAUDE.md) come first: never invent
facts, store ``unknown`` when the source does not say, and never let one audience's documents change
what another audience sees.

R1  Confidence gate       units below ``rule_min_confidence`` (0.70) are not stored; units below
                          ``verify_below_confidence`` (0.75) are stored and wait for a person (verify proposal).
R2  Provenance stamp      a document date may not lie more than a day in the future (upload refused);
                          every unit needs a statement, a source chunk of its own document and a
                          valid date — a date that is malformed or in the future is stored as unknown.
R3  Completeness          a statement needs 12+ characters and may not be a placeholder ("n/a", "tbd");
                          a placeholder reason is stored as "not stated". Adapted: the original also
                          refused units without a 20-character rationale. Echo keeps them (refusing would
                          drop facts the source states) and counts decisions whose reason is not stated.
R4  Deduplication         near-duplicates inside one document (token Jaccard ≥ 0.88) are dropped, and so
                          are near-copies (≥ 0.94) of an active unit already stored for the same startup —
                          but only from a document with exactly the same audience (same visibility, and
                          the same owner when private), so a hidden document never suppresses a unit.
R5  Causal lifecycle      links are typed and run forward in time: ``supersede`` joins two decisions,
                          ``contradiction`` joins facts / decisions / changes; no self-links; the newer
                          unit may not predate the older; the target must still be active when a person
                          confirms. Checked when a link is proposed and again when it is confirmed.
R6  Append-only memory    approved knowledge is never removed silently: when a reprocess or a delete
                          removes a unit, the links a person confirmed on it are closed, the statuses they
                          set on other units are restored, and each change is written to the audit log
                          (itself hash-chained). Reprocessing an unchanged document keeps its units, so
                          their links, verifications and discovery feedback survive.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from fastapi import HTTPException

from . import db
from .governance import audit_event, log, setting

MIN_STATEMENT_CHARS = 12
DUP_IN_DOCUMENT = 0.88
DUP_EXISTING = 0.94
PLACEHOLDERS = {"n/a", "na", "none", "tbd", "unknown", "no reason", "test", "-", "—", "nil", "null", "?"}
LINK_KINDS = {
    "supersede": ({"decision"}, {"decision"}),
    "contradiction": ({"fact", "decision", "change"}, {"fact", "decision", "change"}),
}
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def policy() -> Dict[str, Any]:
    """The rules as the Admin pages and the API show them, with the thresholds in force."""
    return {"rules": [
        {"id": "R1", "name": "Confidence gate",
         "rule": f"Units below {float(setting('rule_min_confidence')):.2f} are not stored; below "
                 f"{float(setting('verify_below_confidence')):.2f} they wait for a person to verify."},
        {"id": "R2", "name": "Provenance stamp",
         "rule": "Document dates may not be in the future; every unit keeps its source chunk; a unit date "
                 "that is malformed or in the future is stored as unknown."},
        {"id": "R3", "name": "Completeness",
         "rule": f"Statements need {MIN_STATEMENT_CHARS}+ characters and no placeholder text; a placeholder "
                 "reason is stored as not stated."},
        {"id": "R4", "name": "Deduplication",
         "rule": f"Near-duplicates in one document (≥ {DUP_IN_DOCUMENT}) and near-copies (≥ {DUP_EXISTING}) of "
                 "an active unit from a document with the same audience are not stored again."},
        {"id": "R5", "name": "Causal lifecycle",
         "rule": "Supersede joins two decisions, newer to older; contradictions join facts, decisions and "
                 "changes; the older unit must still be active when a person confirms."},
        {"id": "R6", "name": "Append-only memory",
         "rule": "Removing a unit closes the links a person confirmed on it and restores the statuses they "
                 "set, with an audit entry for each."},
    ]}


# ---- helpers -------------------------------------------------------------------

def _tokens(text: str) -> Set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", (text or "").lower()))


def jaccard(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _today() -> date:
    return date.today()


def _clean_date(value: Optional[str]) -> Tuple[Optional[str], bool]:
    """(the date to store, whether it was cleared). Unknown stays unknown (None)."""
    if not value:
        return None, False
    v = str(value)[:10]
    if not _ISO.match(v):
        return None, True
    try:
        d = date.fromisoformat(v)
    except ValueError:
        return None, True
    if d > _today() + timedelta(days=1):
        return None, True
    return v, False


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


# ---- R2 at upload ----------------------------------------------------------------

def check_document_date(doc_date: Optional[str], sample: bool = False) -> None:
    """R2: refuse a document dated more than a day ahead. The SAMPLE corpus is exempt: its dates
    are fixed fictional dates and must load whatever the clock says."""
    if not doc_date or sample:
        return
    v = str(doc_date)[:10]
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, "R2: the document date must be a date (YYYY-MM-DD).")
    if d > _today() + timedelta(days=1):
        raise HTTPException(400, f"R2: the document date {v} is in the future. Use the date the document "
                                 "was written, or leave it empty if it is not known.")


# ---- R1–R4 on extracted units -----------------------------------------------------

def _existing_same_audience(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Active units of other documents with exactly this document's audience (R4)."""
    d, m = db.documents, db.memories
    cond = [m.c.document_id != doc["id"], m.c.status.in_(["active", "contested"]), d.c.stage == "Ready",
            d.c.visibility == doc["visibility"],
            (d.c.startup == doc["startup"]) if doc["startup"] else d.c.startup.is_(None)]
    if doc["visibility"] == "private":
        cond.append(d.c.owner == doc["owner"])
    return db.rows(db.select(m.c.id, m.c.kind, m.c.statement, m.c.why)
                   .select_from(m.join(d, d.c.id == m.c.document_id)).where(db.and_(*cond)))


def apply_unit_rules(doc: Dict[str, Any], chunk_ids: Iterable[str], units: Sequence[Dict[str, Any]],
                     existing: Optional[List[Dict[str, Any]]] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Run R2 → R1 → R3 → R4 over extracted unit rows (as they would be inserted).

    Returns the units to store and a report: per rule, how many units it checked, refused or changed,
    plus the refused statements (first 120 characters) so the run shows what was dropped and why.
    """
    floor = float(setting("rule_min_confidence"))
    verify_below = float(setting("verify_below_confidence"))
    own_chunks = set(chunk_ids)
    if existing is None:
        existing = _existing_same_audience(doc)
    report: Dict[str, Any] = {
        "R1": {"checked": 0, "refused": 0, "to_verify": 0},
        "R2": {"checked": 0, "refused": 0, "dates_cleared": 0},
        "R3": {"checked": 0, "refused": 0, "reasons_cleared": 0, "decisions_without_reason": 0},
        "R4": {"checked": 0, "refused_in_document": 0, "refused_existing": 0},
        "refused": [],
    }

    def refuse(rule: str, u: Dict[str, Any], why: str) -> None:
        report["refused"].append({"rule": rule, "kind": u.get("kind"), "statement": _norm(u.get("statement"))[:120],
                                  "why": why})

    kept: List[Dict[str, Any]] = []
    for u in units:
        u = dict(u)
        u["statement"] = _norm(u.get("statement"))
        u["why"] = _norm(u.get("why"))
        # R2 provenance
        report["R2"]["checked"] += 1
        if not u["statement"] or u.get("chunk_id") not in own_chunks or u.get("document_id") != doc["id"]:
            report["R2"]["refused"] += 1
            refuse("R2", u, "no statement or no source passage in this document")
            continue
        u["valid_from"], cleared = _clean_date(u.get("valid_from"))
        if cleared:
            report["R2"]["dates_cleared"] += 1
        u["who"] = _norm(u.get("who")) or "unknown"
        # R1 confidence
        report["R1"]["checked"] += 1
        conf = float(u.get("confidence") if u.get("confidence") is not None else 0.0)
        if conf < floor:
            report["R1"]["refused"] += 1
            refuse("R1", u, f"confidence {conf:.2f} is below {floor:.2f}")
            continue
        if conf < verify_below:
            report["R1"]["to_verify"] += 1
        # R3 completeness
        report["R3"]["checked"] += 1
        if len(u["statement"]) < MIN_STATEMENT_CHARS or u["statement"].lower().strip(" .") in PLACEHOLDERS:
            report["R3"]["refused"] += 1
            refuse("R3", u, "statement too short or a placeholder")
            continue
        if u["why"] and u["why"].lower().strip(" .") in PLACEHOLDERS:
            u["why"] = ""
            report["R3"]["reasons_cleared"] += 1
        if u.get("kind") == "decision" and not u["why"]:
            report["R3"]["decisions_without_reason"] += 1
        # R4 deduplication
        report["R4"]["checked"] += 1
        blob = f"{u['statement']} {u['why']}"
        if any(k.get("kind") == u.get("kind") and jaccard(blob, f"{k['statement']} {k['why']}") >= DUP_IN_DOCUMENT
               for k in kept):
            report["R4"]["refused_in_document"] += 1
            refuse("R4", u, "near-duplicate of another unit in this document")
            continue
        twin = next((e for e in existing if e.get("kind") == u.get("kind")
                     and jaccard(blob, f"{e['statement']} {e.get('why') or ''}") >= DUP_EXISTING), None)
        if twin:
            report["R4"]["refused_existing"] += 1
            refuse("R4", u, f"already stored as unit {twin['id']} from a document with the same audience")
            continue
        kept.append(u)
    return kept, report


def summary(report: Dict[str, Any]) -> str:
    r1, r2, r3, r4 = report["R1"], report["R2"], report["R3"], report["R4"]
    parts = [f"R1 refused {r1['refused']}, {r1['to_verify']} to verify",
             f"R2 refused {r2['refused']}, {r2['dates_cleared']} date(s) set to unknown",
             f"R3 refused {r3['refused']}, {r3['decisions_without_reason']} decision(s) without a stated reason",
             f"R4 refused {r4['refused_in_document'] + r4['refused_existing']}"]
    return "; ".join(parts)


# ---- R5 on links ----------------------------------------------------------------------

def check_link(kind: str, newer: Optional[Dict[str, Any]], older: Optional[Dict[str, Any]],
               at_confirm: bool = False) -> Optional[str]:
    """None when the link may exist, else the R5 reason it may not."""
    if kind not in LINK_KINDS:
        return None
    if not newer or not older:
        return "R5: one of the two units no longer exists."
    if newer["id"] == older["id"]:
        return "R5: a unit cannot be linked to itself."
    src_kinds, tgt_kinds = LINK_KINDS[kind]
    if newer["kind"] not in src_kinds or older["kind"] not in tgt_kinds:
        return f"R5: a {kind} link cannot join a {newer['kind']} to a {older['kind']}."
    if newer.get("valid_from") and older.get("valid_from") and newer["valid_from"] < older["valid_from"]:
        return "R5: the newer unit is dated before the older one."
    if at_confirm:
        if kind == "supersede" and older["status"] != "active":
            return f"R5: the older unit is already {older['status']}."
        if kind == "supersede" and newer["status"] in ("superseded", "revoked"):
            return f"R5: the newer unit is itself {newer['status']}."
        if kind == "contradiction" and ("revoked" in (newer["status"], older["status"])
                                        or "superseded" in (newer["status"], older["status"])):
            return "R5: one of the two units is no longer current."
    return None


# ---- R6 on removal ---------------------------------------------------------------------

def retire_units(memory_ids: Sequence[str], reason: str, by: str = "system", role: str = "system") -> Dict[str, int]:
    """Remove derived units without leaving memory inconsistent (R6).

    For each link a person confirmed on a removed unit: the link is removed, the statuses it set on the
    other unit are restored (unless another standing link still justifies them), its proposal is closed
    with a decision record, and an audit entry is written. Open proposals, discoveries and the units
    themselves are then deleted.
    """
    ids = list(memory_ids)
    out = {"units": len(ids), "links_closed": 0, "statuses_restored": 0, "open_proposals_removed": 0}
    if not ids:
        return out
    gone = set(ids)
    links = db.rows(db.select(db.edges).where(db.or_(db.edges.c.source_id.in_(ids), db.edges.c.target_id.in_(ids))))
    for e in links:
        db.execute(db.delete(db.edges).where(db.edges.c.id == e["id"]))
        out["links_closed"] += 1
        for other in {e["source_id"], e["target_id"]} - gone:
            out["statuses_restored"] += _restore_status(other)
        if e.get("proposal_id"):
            p = db.one(db.select(db.proposals).where(db.proposals.c.id == e["proposal_id"]))
            if p and p["state"] == "confirmed":
                db.execute(db.update(db.proposals).where(db.proposals.c.id == p["id"]).values(state="closed"))
                db.execute(db.update(db.decisions).where(db.decisions.c.proposal_id == p["id"]).values(standing=False))
                db.insert_row(db.decisions, {"id": db.new_id(), "proposal_id": p["id"], "decision": "closed",
                                             "note": f"R6: {reason}", "decided_by": by, "decided_at": db.iso(),
                                             "standing": True})
        audit_event(by, role, "memory.link_closed", f"{e['relation']} {e['source_id']} → {e['target_id']}",
                    "standing", f"closed: {reason}"[:300])
    # proposals still waiting for a person that point at a removed unit
    open_p = db.rows(db.select(db.proposals.c.id).where(db.and_(
        db.proposals.c.state.in_(["open", "need_info"]),
        db.or_(db.proposals.c.source_id.in_(ids), db.proposals.c.target_id.in_(ids)))))
    if open_p:
        db.execute(db.delete(db.proposals).where(db.proposals.c.id.in_([p["id"] for p in open_p])))
        out["open_proposals_removed"] = len(open_p)
    db.execute(db.delete(db.discoveries).where(db.discoveries.c.item_id.in_(ids)))
    db.execute(db.delete(db.memories).where(db.memories.c.id.in_(ids)))
    if out["links_closed"]:
        log("INFO", "rules", f"R6: {out['links_closed']} confirmed link(s) closed — {reason}"[:500])
    return out


def _restore_status(memory_id: str) -> int:
    """Recompute a unit's status from the links that still stand on it. Returns 1 if it changed."""
    m = db.one(db.select(db.memories).where(db.memories.c.id == memory_id))
    if not m or m["status"] == "revoked":
        return 0
    standing = db.rows(db.select(db.edges).where(db.edges.c.target_id == memory_id).where(
        db.edges.c.relation == "supersedes"))
    if standing:
        return 0
    contested = db.rows(db.select(db.edges.c.id).where(db.and_(
        db.edges.c.relation == "contradicts",
        db.or_(db.edges.c.source_id == memory_id, db.edges.c.target_id == memory_id))))
    status = "contested" if contested else "active"
    if m["status"] == status and (status != "active" or not m["invalid_at"]):
        return 0
    db.execute(db.update(db.memories).where(db.memories.c.id == memory_id).values(
        status=status, invalid_at=None if status == "active" else m["invalid_at"]))
    return 1
