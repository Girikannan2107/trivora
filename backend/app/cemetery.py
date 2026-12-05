"""Knowledge Cemetery and lessons.

A document that says a project, feature or pilot was stopped, paused, abandoned or discontinued
becomes a *proposed* cemetery record: what the idea was, what was tried, why it stopped (and the
reason category), what worked, what failed, lessons, reusable assets, what might make it viable
now, and who to talk to. Fields the documents do not state stay ``unknown``. A person confirms the
record in the Review Inbox before anyone else sees it.

When someone proposes an idea that resembles a published record, Echo warns them — and looks for
sourced evidence of **what changed since** (a later policy change, new technology, a new partner),
so an old failure does not kill a good idea whose blocker has gone away.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from . import access, db, review
from .concepts import concept_tokens, kinds, label
from .extract import MONTHS
from .governance import audit_event

SECTION_FIELDS = {
    "goal": "goal", "what we tried": "tried", "what worked": "worked", "what failed": "failed", "lessons": "lessons",
    "lesson": "lessons", "reusable assets": "assets", "assets": "assets", "what might make it viable now": "viable_now",
    "viable now": "viable_now", "contact": "contact", "why we stopped": "why_stopped", "started": "started",
}
REASONS = {
    "technical": r"\b(accuracy|technical|noise|noisy|bug|did not work|failed to|firmware|reliab|latency|model)\b",
    "funding": r"\b(grant|funding|funds|subsidy|runway|investor|ran out of money|not renewed)\b",
    "market": r"\b(demand|customers? (?:would not|did not)|willing to pay|no market|adoption|pricing)\b",
    "team": r"\b(co-?founder left|team left|bandwidth|hiring|key person)\b",
    "regulation": r"\b(regulat|licen[cs]e|compliance|rbi|approval was denied)\b",
    "timing": r"\b(too early|timing|season|not ready yet)\b",
}
STATUS_WORDS = [("paus", "paused"), ("abandon", "abandoned"), ("discontinu", "discontinued"), ("shut down", "discontinued"),
                ("cancel", "discontinued"), ("halt", "paused"), ("stopp", "discontinued"), ("reject", "rejected")]


def classify_reason(why: str) -> str:
    if not why or why == "unknown":
        return "unknown"
    low = why.lower()
    explicit = re.search(r"this was (?:an?|the) (\w+) (?:problem|failure|issue|reason)", low)
    if explicit and explicit.group(1) in REASONS:
        return explicit.group(1)
    low = re.sub(r"\bnot (?:an?|the) \w+ (?:one|problem|failure|issue)\b", " ", low)
    scores = {r: len(re.findall(p, low)) for r, p in REASONS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "other"


def _month(text: str) -> Optional[str]:
    m = re.search(r"(?<!until )(?<!by )\b(" + "|".join(MONTHS) + r")\s+(20\d\d)\b", text, re.I)
    return f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}" if m else None


def _idea_name(stop_statement: str, title: str) -> str:
    m = re.search(r"\b(?:the|our)\s+([\w\s-]{3,60}?)\s+(?:was|were|is|has been)\s+(?:\w+\s)?"
                  r"(discontinued|abandoned|stopped|paused|shut down|cancelled|halted|dropped)", stop_statement, re.I)
    if m:
        name = m.group(1).strip()
        return name[0].upper() + name[1:]
    m = re.search(r"\b(?:pausing|stopping|discontinuing|abandoning|shutting down|winding down|dropping)\s+(?:the|our)\s+"
                  r"([\w\s-]{3,60}?)(?=\s+(?:from|in|on|until|for|after)\b|[.,]|$)", stop_statement, re.I)
    if m:
        return m.group(1).strip()[0].upper() + m.group(1).strip()[1:]
    m = re.match(r"^\s*([A-Z][\w\s-]{2,40}?)\s+(?:was\s+|is\s+)?(paused|discontinued|abandoned|stopped|cancelled|halted)\b",
                 stop_statement)
    if m and m.group(1).lower() not in ("we", "it", "this"):
        return m.group(1).strip()
    t = re.split(r"\s+[—–-]\s+", title)[0]
    return re.sub(r"\b(retrospective|update)\b", "", t, flags=re.I).strip() or title


def propose_from_document(doc_id: str, run_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    stop = db.one(db.select(db.memories).where(db.and_(db.memories.c.document_id == doc_id,
                                                       db.memories.c.kind == "stop")).limit(1))
    if not stop:
        return None
    if db.one(db.select(db.proposals.c.id).where(db.and_(db.proposals.c.kind == "cemetery",
                                                         db.proposals.c.source_id == doc_id)).limit(1)):
        return None
    doc = db.one(db.select(db.documents).where(db.documents.c.id == doc_id))
    chunks = db.rows(db.select(db.chunks).where(db.chunks.c.document_id == doc_id).order_by(db.chunks.c.ord))
    fields: Dict[str, str] = {}
    for c in chunks:
        key = SECTION_FIELDS.get((c["section"] or "").lower().strip())
        if key:
            body = re.sub(r"\s+", " ", re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", c["text"], flags=re.M)).strip()
            fields[key] = (fields.get(key, "") + " " + body).strip()
    lessons = db.rows(db.select(db.memories.c.statement).where(db.and_(db.memories.c.document_id == doc_id,
                                                                       db.memories.c.kind == "lesson")))
    why = fields.get("why_stopped") or stop["why"] or ""
    status = next((s for w, s in STATUS_WORDS if w in stop["statement"].lower()), "discontinued")
    startup = db.one(db.select(db.startups).where(db.startups.c.name == doc["startup"])) if doc["startup"] else None
    contact = fields.get("contact") or (f"{startup['contact']} (startup contact)" if startup and startup["contact"]
                                        else "unknown")
    text_all = " ".join(c["text"] for c in chunks)
    record = {
        "id": db.new_id(), "ref": review.next_ref("C", db.cemetery),
        "idea": _idea_name(stop["statement"], doc["title"])[:400], "startup": doc["startup"],
        "cohort": doc["cohort"] or "", "started": fields.get("started") or None,
        "stopped": stop["valid_from"] if stop["valid_from"] and stop["valid_from"] != doc["doc_date"]
        else (_month(stop["statement"]) or doc["doc_date"]),
        "status": status, "goal": fields.get("goal", "unknown"), "tried": fields.get("tried", "unknown"),
        "why_stopped": why or "unknown", "reason": classify_reason(why), "worked": fields.get("worked", "unknown"),
        "failed": fields.get("failed", "unknown"),
        "lessons": fields.get("lessons") or ("; ".join(x["statement"] for x in lessons) if lessons else "unknown"),
        "assets": fields.get("assets", "unknown"), "viable_now": fields.get("viable_now", "unknown"),
        "contact": contact[:200],
        "sources": [{"memory_id": stop["id"], "chunk_id": stop["chunk_id"], "document_id": doc_id}],
        "concepts": sorted(concept_tokens(text_all)), "visibility": doc["visibility"], "owner": doc["owner"],
        "state": "proposed", "confirmed_by": "", "created_at": db.iso(),
    }
    merged = _merge_into_existing(record)
    if merged:
        return merged
    db.insert_row(db.cemetery, record)
    review.create("cemetery", doc_id, record["id"],
                  f"“{doc['title']}” says: {stop['statement'][:200]} Reason category: {record['reason']}.",
                  stop["confidence"], payload={"document_title": doc["title"]}, run_id=run_id)
    return record


def _months_apart(a: Optional[str], b: Optional[str]) -> int:
    if not a or not b:
        return 99
    return abs((int(a[:4]) * 12 + int(a[5:7])) - (int(b[:4]) * 12 + int(b[5:7])))


def _merge_into_existing(new: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Two documents about the same stop (an email, then the retrospective) make one record: the
    later document fills the fields the first left unknown, and both are kept as sources."""
    if not new["startup"]:
        return None
    for old in db.rows(db.select(db.cemetery).where(db.and_(db.cemetery.c.startup == new["startup"],
                                                            db.cemetery.c.state != "rejected"))):
        if _months_apart(old["stopped"], new["stopped"]) > 1:
            continue
        if not (set(old["concepts"] or []) & set(new["concepts"] or [])):
            continue
        changes: Dict[str, Any] = {}
        fields = ("goal", "tried", "why_stopped", "worked", "failed", "lessons", "assets", "viable_now", "contact")
        rank = {access.PRIVATE: 0, access.SHARED: 1, access.PROGRAMME: 2}
        if rank[new["visibility"]] > rank[old["visibility"]] and new["why_stopped"] != "unknown":
            # The newer, more open document states the stop fully: it becomes the record's basis, so the
            # record can be shown at its visibility. The older source stays listed, filtered per reader.
            changes = {k: new[k] for k in fields + ("idea", "stopped", "status", "reason", "visibility")}
            changes["sources"] = new["sources"] + (old["sources"] or [])
            changes["concepts"] = new["concepts"]
        else:
            for k in fields:
                if (old[k] in ("", "unknown", None) or old[k].endswith("(startup contact)")) and new[k] not in ("", "unknown"):
                    changes[k] = new[k]
            if "why_stopped" in changes:
                changes["reason"] = classify_reason(changes["why_stopped"])
            changes["sources"] = (old["sources"] or []) + new["sources"]
            changes["concepts"] = sorted(set(old["concepts"] or []) | set(new["concepts"] or []))
            changes["visibility"] = access.most_restrictive(old["visibility"], new["visibility"])
        db.execute(db.update(db.cemetery).where(db.cemetery.c.id == old["id"]).values(**changes))
        return {**old, **changes, "merged": True}
    return None


def records(scope: access.Scope, include_proposed: bool = False, q: str = "", reason: str = "") -> List[Dict]:
    stmt = db.select(db.cemetery).where(access.cemetery_clause(scope, include_proposed)).order_by(
        db.cemetery.c.stopped.desc())
    if reason:
        stmt = stmt.where(db.cemetery.c.reason == reason)
    out = db.rows(stmt)
    if q:
        ql = q.lower()
        out = [r for r in out if ql in " ".join(str(r[k]) for k in ("idea", "startup", "goal", "tried", "why_stopped",
                                                                     "lessons", "assets")).lower()]
    visible = {d["id"] for d in access.documents(scope, columns=[db.documents.c.id])}
    for r in out:
        r["concept_labels"] = [label(c) for c in r["concepts"] or []]
        r["sources"] = [x for x in r["sources"] or [] if x.get("document_id") in visible]
    return out


def record(scope: access.Scope, rec_id: str) -> Dict[str, Any]:
    r = db.one(db.select(db.cemetery).where(db.and_(db.cemetery.c.id == rec_id,
                                                    access.cemetery_clause(scope, include_proposed=True))))
    if not r:
        raise HTTPException(404, "Not found.")
    r["concept_labels"] = [label(c) for c in r["concepts"] or []]
    visible = {d["id"] for d in access.documents(scope, columns=[db.documents.c.id])}
    r["sources"] = [x for x in r["sources"] or [] if x.get("document_id") in visible]
    r["revivals"] = [e for e in access.edges(scope, where=[db.edges.c.relation == "revived_as",
                                                            db.edges.c.target_id == rec_id])]
    r["changed_since"] = changed_since(scope, r)
    return r


def changed_since(scope: access.Scope, rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Visible ``change`` units dated after the record stopped that address its blocker."""
    blocker = concept_tokens(f"{rec['why_stopped']} {rec['viable_now']}")
    rec_concepts = set(rec["concepts"] or [])
    out = []
    for m in access.memories(scope, where=[db.memories.c.kind == "change"]):
        if rec["stopped"] and m["valid_from"] and m["valid_from"] <= rec["stopped"]:
            continue
        mc = concept_tokens(m["statement"])
        hits = mc & blocker & rec_concepts or (mc & blocker if kinds(mc & blocker, "domain") else set())
        if hits:
            d = db.one(db.select(db.documents.c.title, db.documents.c.doc_date).where(
                db.documents.c.id == m["document_id"])) or {}
            out.append({"memory_id": m["id"], "chunk_id": m["chunk_id"], "document_id": m["document_id"],
                        "title": d.get("title"), "date": m["valid_from"] or d.get("doc_date"),
                        "statement": m["statement"], "addresses": [label(c) for c in sorted(hits)]})
    return out


def revive(scope: access.Scope, rec_id: str, memory_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    rec = record(scope, rec_id)
    mem = access.memory(scope, memory_id)
    edge = {"id": db.new_id(), "source_id": mem["id"], "target_id": rec["id"], "relation": "revived_as",
            "reasoning": f"{user['full_name']} linked “{mem['statement'][:120]}” to the cemetery record "
                         f"“{rec['idea']}”.", "created_by": user["username"], "created_at": db.iso(),
            "proposal_id": None}
    db.insert_row(db.edges, edge)
    audit_event(user["username"], user["role"], "cemetery.revive", rec["ref"], "", memory_id)
    return edge


# ---- lessons -----------------------------------------------------------------

def propose_lesson(user: Dict[str, Any], text: str, context: str = "", startup: Optional[str] = None,
                   visibility: str = "programme", source_memory_id: Optional[str] = None) -> Dict[str, Any]:
    text = text.strip()
    if len(text) < 20:
        raise HTTPException(400, "A lesson needs at least 20 characters.")
    if startup is None and user["role"] == "founder":
        startup = (user.get("startups") or [None])[0]
    lesson = db.insert_row(db.lessons, {
        "id": db.new_id(), "text": text[:2000], "context": context[:500], "owner": user["username"],
        "startup": startup, "source_memory_id": source_memory_id, "visibility": visibility,
        "status": "owner_approved", "owner_approved": True, "manager_approved": False, "created_at": db.iso()})
    review.create("lesson", None, lesson["id"], f"{user['full_name']} proposes a lesson for the hub: {text[:200]}",
                  0.9, payload={"context": context})
    audit_event(user["username"], user["role"], "lesson.propose", lesson["id"], "", text[:200])
    return lesson


def lessons(scope: access.Scope) -> List[Dict[str, Any]]:
    return db.rows(db.select(db.lessons).where(access.lessons_clause(scope)).order_by(db.lessons.c.created_at.desc()))


def lesson_feedback(scope: access.Scope, lesson_id: str, helped: bool) -> Dict[str, Any]:
    row = db.one(db.select(db.lessons).where(db.and_(db.lessons.c.id == lesson_id, access.lessons_clause(scope))))
    if not row:
        raise HTTPException(404, "Not found.")
    col = "helped" if helped else "not_helped"
    db.execute(db.update(db.lessons).where(db.lessons.c.id == lesson_id).values(**{col: (row[col] or 0) + 1}))
    return db.one(db.select(db.lessons).where(db.lessons.c.id == lesson_id))
