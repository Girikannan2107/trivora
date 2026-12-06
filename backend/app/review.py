"""Review Inbox: everything the engine proposes waits here for a person.

Proposal kinds
* ``supersede``     — a newer decision replaces an older one (older → superseded, edge ``supersedes``)
* ``contradiction`` — two records state different facts (both → contested, edge ``contradicts``)
* ``cemetery``      — a stopped project becomes a Knowledge Cemetery record (published on confirm)
* ``lesson``        — a founder's lesson waits for the programme manager before it is published
* ``verify``        — a low-confidence unit waits for a person to verify it

Every decision is stored, audited and can be undone; nothing the engine proposes changes memory
until a person confirms it.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from . import access, db
from .governance import audit_event

KINDS = ("supersede", "contradiction", "cemetery", "lesson", "verify")
REVIEWER_ROLES = ("manager", "admin")


def next_ref(prefix: str, table) -> str:
    """The next free reference (R-0007, C-0003). Taken from the highest one in use, not the row count,
    so deleting a row never makes two records share a reference."""
    refs = db.rows(db.select(table.c.ref).where(table.c.ref.like(f"{prefix}-%")))
    top = max((int(r["ref"].split("-", 1)[1]) for r in refs if r["ref"].split("-", 1)[1].isdigit()), default=0)
    return f"{prefix}-{top + 1:04d}"


def create(kind: str, source_id: Optional[str], target_id: Optional[str], reasoning: str, score: float = 0.0,
           payload: Optional[Dict[str, Any]] = None, engine: str = "heuristic", run_id: Optional[str] = None) -> Dict:
    existing = db.one(db.select(db.proposals).where(db.and_(
        db.proposals.c.kind == kind, db.proposals.c.source_id == source_id, db.proposals.c.target_id == target_id)))
    if existing:
        return existing
    return db.insert_row(db.proposals, {
        "id": db.new_id(), "ref": next_ref("R", db.proposals), "kind": kind, "source_id": source_id,
        "target_id": target_id, "payload": payload or {}, "reasoning": reasoning[:2000], "score": round(score, 3),
        "engine": engine, "state": "open", "created_at": db.iso(), "run_id": run_id})


def _memory_brief(mid: Optional[str]) -> Optional[Dict[str, Any]]:
    if not mid:
        return None
    m = db.one(db.select(db.memories).where(db.memories.c.id == mid))
    if not m:
        return None
    d = db.one(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.doc_date, db.documents.c.visibility)
               .where(db.documents.c.id == m["document_id"])) or {}
    return {"id": m["id"], "kind": m["kind"], "statement": m["statement"], "why": m["why"], "status": m["status"],
            "startup": m["startup"], "valid_from": m["valid_from"], "chunk_id": m["chunk_id"],
            "document": {"id": d.get("id"), "title": d.get("title"), "date": d.get("doc_date"),
                         "visibility": d.get("visibility")}}


def describe(p: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(p)
    if p["kind"] in ("supersede", "contradiction", "verify"):
        out["source"] = _memory_brief(p["source_id"])
        out["target"] = _memory_brief(p["target_id"])
    elif p["kind"] == "cemetery":
        out["record"] = db.one(db.select(db.cemetery).where(db.cemetery.c.id == p["target_id"]))
    elif p["kind"] == "lesson":
        out["lesson"] = db.one(db.select(db.lessons).where(db.lessons.c.id == p["target_id"]))
    hist = db.rows(db.select(db.decisions).where(db.decisions.c.proposal_id == p["id"])
                   .order_by(db.decisions.c.decided_at))
    out["history"] = hist
    return out


def inbox(user: Dict[str, Any], state: str = "open", kind: Optional[str] = None) -> List[Dict[str, Any]]:
    if user["role"] not in REVIEWER_ROLES:
        raise HTTPException(403, "Only the programme manager reviews proposals.")
    stmt = db.select(db.proposals).order_by(db.proposals.c.created_at)
    if state == "open":
        stmt = stmt.where(db.proposals.c.state.in_(["open", "need_info"]))
    elif state != "all":
        stmt = stmt.where(db.proposals.c.state == state)
    if kind:
        stmt = stmt.where(db.proposals.c.kind == kind)
    return [describe(p) for p in db.rows(stmt)]


def counts() -> Dict[str, int]:
    rows = db.rows(db.select(db.proposals.c.kind, db.func.count().label("n"))
                   .where(db.proposals.c.state.in_(["open", "need_info"])).group_by(db.proposals.c.kind))
    out = {k: 0 for k in KINDS}
    out.update({r["kind"]: r["n"] for r in rows})
    out["total"] = sum(out[k] for k in KINDS)
    return out


def _apply(p: Dict[str, Any], decision: str, user: Dict[str, Any]) -> None:
    now = db.iso()
    kind = p["kind"]
    if kind == "supersede" and decision == "confirm":
        new = db.one(db.select(db.memories).where(db.memories.c.id == p["source_id"]))
        db.execute(db.update(db.memories).where(db.memories.c.id == p["target_id"]).values(
            status="superseded", invalid_at=(new or {}).get("valid_from") or now[:10]))
        db.insert_row(db.edges, {"id": db.new_id(), "source_id": p["source_id"], "target_id": p["target_id"],
                                 "relation": "supersedes", "reasoning": p["reasoning"], "created_by": user["username"],
                                 "created_at": now, "proposal_id": p["id"]})
    elif kind == "contradiction" and decision == "confirm":
        db.execute(db.update(db.memories).where(db.memories.c.id.in_([p["source_id"], p["target_id"]]))
                   .values(status="contested"))
        db.insert_row(db.edges, {"id": db.new_id(), "source_id": p["source_id"], "target_id": p["target_id"],
                                 "relation": "contradicts", "reasoning": p["reasoning"],
                                 "created_by": user["username"], "created_at": now, "proposal_id": p["id"]})
    elif kind == "cemetery":
        db.execute(db.update(db.cemetery).where(db.cemetery.c.id == p["target_id"]).values(
            state="published" if decision == "confirm" else "rejected",
            confirmed_by=user["username"] if decision == "confirm" else ""))
    elif kind == "lesson":
        if decision == "confirm":
            db.execute(db.update(db.lessons).where(db.lessons.c.id == p["target_id"]).values(
                status="published", manager_approved=True))
        else:
            db.execute(db.update(db.lessons).where(db.lessons.c.id == p["target_id"]).values(status="rejected"))
    elif kind == "verify":
        if decision == "confirm":
            db.execute(db.update(db.memories).where(db.memories.c.id == p["source_id"]).values(verified=True))
        else:
            db.execute(db.update(db.memories).where(db.memories.c.id == p["source_id"]).values(status="revoked"))


def _revert(p: Dict[str, Any], decision: str) -> None:
    kind = p["kind"]
    db.execute(db.delete(db.edges).where(db.edges.c.proposal_id == p["id"]))
    if kind == "supersede" and decision == "confirm":
        db.execute(db.update(db.memories).where(db.memories.c.id == p["target_id"]).values(
            status="active", invalid_at=None))
    elif kind == "contradiction" and decision == "confirm":
        db.execute(db.update(db.memories).where(db.memories.c.id.in_([p["source_id"], p["target_id"]]))
                   .values(status="active"))
    elif kind == "cemetery":
        db.execute(db.update(db.cemetery).where(db.cemetery.c.id == p["target_id"]).values(
            state="proposed", confirmed_by=""))
    elif kind == "lesson":
        db.execute(db.update(db.lessons).where(db.lessons.c.id == p["target_id"]).values(
            status="owner_approved", manager_approved=False))
    elif kind == "verify":
        db.execute(db.update(db.memories).where(db.memories.c.id == p["source_id"]).values(
            verified=False, status="active"))


def decide(proposal_id: str, decision: str, note: str, user: Dict[str, Any]) -> Dict[str, Any]:
    if user["role"] not in REVIEWER_ROLES:
        raise HTTPException(403, "Only the programme manager reviews proposals.")
    if decision not in ("confirm", "reject", "need_info"):
        raise HTTPException(400, "decision must be confirm, reject or need_info")
    p = db.one(db.select(db.proposals).where(db.proposals.c.id == proposal_id))
    if not p:
        raise HTTPException(404, "Not found.")
    if p["state"] not in ("open", "need_info"):
        raise HTTPException(409, f"Already {p['state']}. Undo it first.")
    if decision == "need_info" and not note.strip():
        raise HTTPException(400, "Say what information is needed.")
    if decision == "confirm" and p["kind"] in ("supersede", "contradiction", "verify"):
        from . import rules

        newer = db.one(db.select(db.memories).where(db.memories.c.id == p["source_id"]))
        older = db.one(db.select(db.memories).where(db.memories.c.id == p["target_id"])) if p["target_id"] else None
        why = (rules.check_link(p["kind"], newer, older, at_confirm=True) if p["kind"] != "verify"
               else (None if newer else "R5: the unit no longer exists."))
        if why:
            raise HTTPException(409, why)
    if decision != "need_info":
        _apply(p, decision, user)
    state = {"confirm": "confirmed", "reject": "rejected", "need_info": "need_info"}[decision]
    db.execute(db.update(db.proposals).where(db.proposals.c.id == p["id"]).values(state=state))
    db.insert_row(db.decisions, {"id": db.new_id(), "proposal_id": p["id"], "decision": decision, "note": note,
                                 "decided_by": user["username"], "decided_at": db.iso(), "standing": True})
    audit_event(user["username"], user["role"], f"review.{decision}", f"{p['ref']} {p['kind']}",
                p["state"], state)
    _invalidate()
    return describe(db.one(db.select(db.proposals).where(db.proposals.c.id == p["id"])))


def undo(proposal_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    if user["role"] not in REVIEWER_ROLES:
        raise HTTPException(403, "Only the programme manager reviews proposals.")
    p = db.one(db.select(db.proposals).where(db.proposals.c.id == proposal_id))
    if not p:
        raise HTTPException(404, "Not found.")
    last = db.one(db.select(db.decisions).where(db.and_(db.decisions.c.proposal_id == p["id"],
                                                        db.decisions.c.standing == True))  # noqa: E712
                  .order_by(db.decisions.c.decided_at.desc()).limit(1))
    if not last:
        raise HTTPException(409, "Nothing to undo.")
    if last["decision"] == "closed":
        raise HTTPException(409, f"Closed under R6: {last['note'][4:] or 'a unit it linked was removed'}. "
                                 "Nothing to undo.")
    if last["decision"] != "need_info":
        _revert(p, last["decision"])
    db.execute(db.update(db.decisions).where(db.decisions.c.id == last["id"]).values(standing=False))
    db.execute(db.update(db.proposals).where(db.proposals.c.id == p["id"]).values(state="open"))
    audit_event(user["username"], user["role"], "review.undo", f"{p['ref']} {p['kind']}", p["state"], "open")
    _invalidate()
    return describe(db.one(db.select(db.proposals).where(db.proposals.c.id == p["id"])))


def _invalidate() -> None:
    from . import retrieval

    retrieval.invalidate()


def visible_to(scope: access.Scope, p: Dict[str, Any]) -> bool:
    """Proposals are a manager's tool; kept for completeness of the access layer."""
    return scope.all_access
