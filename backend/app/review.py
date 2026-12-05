"""Review bench: a person confirms, rejects or asks for more on every engine proposal.

Confirming an evolution proposal writes the edge and moves the older memory's status
(SUPERSEDED / REVOKED_CANDIDATE); confirming a thin-evidence memory marks it verified.
Rejecting changes nothing in the graph. Every decision is signed, kept (a newer decision
on the same case supersedes, never deletes, the older one) and written to the audit log.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from . import db
from .governance import audit_event
from .ruleset import check_edge

TRIGGER_LABELS = {
    "invalidate": "Constraint lifted",
    "supersede": "Decision superseded",
    "solves": "Problem solved",
    "thin_evidence": "Thin evidence",
}
STATE_LABELS = {"open": "Awaiting review", "need_info": "Needs info", "confirmed": "Confirmed",
                "rejected": "Rejected", "closed": "Closed · moot"}
TRIGGER_ORDER = ["invalidate", "supersede", "solves", "thin_evidence"]


def _memory(mid: Optional[str]) -> Optional[Dict[str, Any]]:
    if not mid:
        return None
    m = db.one(db.select(db.memories).where(db.memories.c.id == mid))
    if not m:
        return None
    m.pop("embedding", None)
    doc = db.one(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.original_language,
                           db.documents.c.author, db.documents.c.filename)
                 .where(db.documents.c.id == m["document_id"]))
    m["document"] = doc
    return m


def _engine_said(p: Dict[str, Any]) -> str:
    if p["kind"] == "evolution":
        return f"{p['relation_type']} · {p['score']:.0f}"
    return f"Verify · {p['score']:.0f}"


def case_row(p: Dict[str, Any]) -> Dict[str, Any]:
    src = _memory(p["source_memory_id"])
    tgt = _memory(p["target_memory_id"])
    title = src["summary"] if src else "(memory missing)"
    return {
        **p,
        "trigger_label": TRIGGER_LABELS.get(p["trigger"], p["trigger"]),
        "title": title,
        "space": src["project_name"] if src else "",
        "target_space": tgt["project_name"] if tgt else "",
        "target_title": tgt["summary"] if tgt else None,
        "engine_said": _engine_said(p),
    }


def list_cases(state: str = "open", q: str = "", trigger: str = "") -> List[Dict[str, Any]]:
    stmt = db.select(db.proposals)
    if state == "open":
        stmt = stmt.where(db.proposals.c.state.in_(["open", "need_info"]))
    elif state != "all":
        stmt = stmt.where(db.proposals.c.state == state)
    if trigger:
        stmt = stmt.where(db.proposals.c.trigger == trigger)
    out = [case_row(p) for p in db.rows(stmt)]
    if q:
        ql = q.lower()
        out = [c for c in out if ql in c["ref"].lower() or ql in c["title"].lower() or ql in c["space"].lower()
               or ql in (c["target_title"] or "").lower()]
    out.sort(key=lambda c: (TRIGGER_ORDER.index(c["trigger"]) if c["trigger"] in TRIGGER_ORDER else 9,
                            -c["score"], c["created_at"]))
    return out


def case_detail(pid: str) -> Dict[str, Any]:
    p = db.one(db.select(db.proposals).where(db.proposals.c.id == pid))
    if not p:
        raise HTTPException(404, "No such case.")
    row = case_row(p)
    row["source"] = _memory(p["source_memory_id"])
    row["target"] = _memory(p["target_memory_id"])
    row["history"] = db.rows(db.select(db.decisions).where(db.decisions.c.proposal_id == pid)
                             .order_by(db.decisions.c.decided_at.desc()))
    # What the target's history already looks like
    if row["target"]:
        row["target_edges"] = db.rows(db.select(db.edges).where(
            (db.edges.c.target_memory_id == p["target_memory_id"]) | (db.edges.c.source_memory_id == p["target_memory_id"])))
    else:
        row["target_edges"] = []
    if p.get("run_id"):
        run = db.one(db.select(db.runs.c.id, db.runs.c.name, db.runs.c.started_at).where(db.runs.c.id == p["run_id"]))
        row["run"] = run
    factors = []
    if p["kind"] == "evolution" and row["source"] and row["target"]:
        shared = sorted({x.lower() for x in row["source"].get("phrases") or []} &
                        {x.lower() for x in row["target"].get("phrases") or []})
        factors.append({"weight": "+3" if p["score"] >= 75 else "+2", "label": "Engine score",
                        "value": f"{p['score']:.0f} / 100 ({p['engine']})"})
        if shared:
            factors.append({"weight": f"+{min(3, len(shared))}", "label": "Shared phrases", "value": ", ".join(shared[:8])})
        factors.append({"weight": "+1", "label": "Chronology",
                        "value": f"{row['target']['memory_date'][:10]} → {row['source']['memory_date'][:10]}"})
        if row["source"]["project_name"] != row["target"]["project_name"]:
            factors.append({"weight": "+1", "label": "Cross-startup",
                            "value": f"{row['target']['project_name']} → {row['source']['project_name']}"})
        factors.append({"weight": "→", "label": "If confirmed",
                        "value": f"'{row['target']['summary'][:80]}' becomes {p['target_new_status'] or 'linked'}"})
    elif row["source"]:
        factors.append({"weight": "+1", "label": "Extraction confidence",
                        "value": f"{row['source']['confidence_score']:.2f}"})
        factors.append({"weight": "→", "label": "If confirmed", "value": "the memory is marked verified"})
    row["factors"] = factors
    return row


def decide(pid: str, decision: str, note: str, user: Dict[str, Any]) -> Dict[str, Any]:
    if user["role"] == "admin":
        raise HTTPException(403, "Administrators record no review decisions.")
    if user["role"] != "analyst":
        raise HTTPException(403, "Only program analysts decide review cases.")
    p = db.one(db.select(db.proposals).where(db.proposals.c.id == pid))
    if not p:
        raise HTTPException(404, "No such case.")
    if p["state"] in {"confirmed", "rejected"}:
        raise HTTPException(409, f"This case is already {p['state']}. Undo it first.")
    if decision == "need_info" and not note.strip():
        raise HTTPException(422, "Say what information is needed.")

    edge_id = None
    if decision == "confirm":
        src = db.one(db.select(db.memories).where(db.memories.c.id == p["source_memory_id"]))
        if p["kind"] == "evolution":
            tgt = db.one(db.select(db.memories).where(db.memories.c.id == p["target_memory_id"]))
            if not src or not tgt:
                raise HTTPException(409, "A memory in this case no longer exists.")
            try:
                new_status = check_edge(p["relation_type"], src, tgt)
            except ValueError as exc:
                raise HTTPException(409, str(exc))
            edge_id = db.new_id()
            db.insert_row(db.edges, {
                "id": edge_id, "source_memory_id": src["id"], "target_memory_id": tgt["id"],
                "relation_type": p["relation_type"], "reasoning": p["reasoning"], "created_at": db.iso(),
                "confirmed_by": user["username"], "proposal_id": pid})
            if new_status:
                db.execute(db.update(db.memories).where(db.memories.c.id == tgt["id"]).values(status=new_status))
                # Other open proposals that would move the same memory are now moot: close them, on record.
                db.execute(db.update(db.proposals).where(
                    (db.proposals.c.target_memory_id == tgt["id"]) & (db.proposals.c.id != pid) &
                    db.proposals.c.state.in_(["open", "need_info"]) &
                    db.proposals.c.relation_type.in_(["SUPERSEDES", "INVALIDATES_CONSTRAINT"])
                ).values(state="closed"))
        else:
            db.execute(db.update(db.memories).where(db.memories.c.id == p["source_memory_id"]).values(verified=True))

    new_state = {"confirm": "confirmed", "reject": "rejected", "need_info": "need_info"}[decision]
    db.execute(db.update(db.decisions).where(db.decisions.c.proposal_id == pid).values(standing=False))
    rec = {"id": db.new_id(), "proposal_id": pid, "decision": decision, "note": note.strip(),
           "decided_by": user["username"], "decided_at": db.iso(), "engine_said": _engine_said(p),
           "overturned": decision == "reject", "standing": True}
    db.insert_row(db.decisions, rec)
    db.execute(db.update(db.proposals).where(db.proposals.c.id == pid).values(state=new_state))
    audit_event(user["username"], user["role"], f"Review: {decision.replace('_', ' ')}", p["ref"], p["state"],
                new_state + (f" · {note.strip()}" if note.strip() else ""))
    return {"case": case_detail(pid), "edge_id": edge_id}


def undo_last(user: Dict[str, Any]) -> Dict[str, Any]:
    """Undo this person's latest standing decision. The decision stays on record, superseded."""
    last = db.one(db.select(db.decisions).where((db.decisions.c.decided_by == user["username"]) &
                                                (db.decisions.c.standing == True))  # noqa: E712
                  .order_by(db.decisions.c.decided_at.desc()).limit(1))
    if not last:
        raise HTTPException(404, "You have no decision to undo.")
    p = db.one(db.select(db.proposals).where(db.proposals.c.id == last["proposal_id"]))
    if last["decision"] == "confirm" and p:
        if p["kind"] == "evolution":
            # The edge exists only because of this decision, so it goes with it; the decision itself,
            # and the audit entries for both the confirm and the undo, stay on record.
            db.execute(db.delete(db.edges).where(db.edges.c.proposal_id == p["id"]))
            if p["target_new_status"]:
                db.execute(db.update(db.memories).where(db.memories.c.id == p["target_memory_id"]).values(status="ACTIVE"))
                db.execute(db.update(db.proposals).where((db.proposals.c.target_memory_id == p["target_memory_id"]) &
                                                         (db.proposals.c.state == "closed")).values(state="open"))
        else:
            db.execute(db.update(db.memories).where(db.memories.c.id == p["source_memory_id"]).values(verified=False))
    db.execute(db.update(db.decisions).where(db.decisions.c.id == last["id"]).values(standing=False))
    db.execute(db.update(db.proposals).where(db.proposals.c.id == last["proposal_id"]).values(state="open"))
    audit_event(user["username"], user["role"], "Review: undo", p["ref"] if p else "", last["decision"], "open")
    return {"undone": last, "case": case_detail(last["proposal_id"])}


def decision_trail(reviewer: str = "", decision: str = "") -> List[Dict[str, Any]]:
    stmt = db.select(db.decisions).order_by(db.decisions.c.decided_at.desc())
    if reviewer:
        stmt = stmt.where(db.decisions.c.decided_by == reviewer)
    if decision:
        stmt = stmt.where(db.decisions.c.decision == decision)
    out = []
    refs = {p["id"]: p for p in db.rows(db.select(db.proposals.c.id, db.proposals.c.ref, db.proposals.c.trigger,
                                                  db.proposals.c.source_memory_id))}
    for d in db.rows(stmt):
        p = refs.get(d["proposal_id"], {})
        src = db.one(db.select(db.memories.c.summary, db.memories.c.project_name)
                     .where(db.memories.c.id == p.get("source_memory_id"))) if p else None
        out.append({**d, "ref": p.get("ref", ""), "trigger_label": TRIGGER_LABELS.get(p.get("trigger", ""), ""),
                    "title": src["summary"] if src else "", "space": src["project_name"] if src else ""})
    return out
