"""Wiki, FAQ base, processing queue, chat forks and experiments.

Ideas taken from knowledge-base products (an automatic wiki built from extracted entities, a parsing
timeline with a task queue, a curated FAQ base, forking a chat from an earlier turn). No code was
copied: everything here is built on Echo's own tables.

Access rules are the same as everywhere else in Echo:

* Wiki pages are entities from the knowledge layer. A page exists for a caller only when a document
  they may read mentions the entity, and every section on it is read through the same SQL scope.
* Editor notes and FAQ entries carry ``visibility`` / ``startup`` / ``owner`` like documents, and are
  filtered with :func:`app.access.visibility_clause` in the query that loads them.
* A note or FAQ built from documents is never more visible than the most restricted source.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

from . import access, db, layer, tracking
from .access import PRIVATE, PROGRAMME, SHARED, VISIBILITY

STOP = set("""a an the and or of to in on for by with at from is are was were be been do does did what why how
when who which whom whose where this that these those it its into about as not no we our you your they their
there here can could should would will shall may might has have had than then so if any all""".split())


def _terms(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2 and w not in STOP}


def _overlap(q: set, t: set) -> float:
    if not q or not t:
        return 0.0
    return len(q & t) / len(q | t) ** 0.5 / len(q) ** 0.5


def _source_limits(scope: access.Scope, sources: Iterable[str], visibility: str,
                   startup: Optional[str]) -> tuple[str, Optional[str], List[str]]:
    """Narrow ``visibility`` so the item is never wider than the documents it came from.
    Only documents the caller may read count as sources."""
    ids = [s for s in dict.fromkeys(sources or []) if s]
    if not ids:
        return visibility, startup, []
    docs = access.documents(scope, where=[db.documents.c.id.in_(ids)],
                            columns=[db.documents.c.id, db.documents.c.visibility, db.documents.c.startup])
    if len(docs) != len(ids):
        raise HTTPException(404, "A source document was not found.")
    vis = access.most_restrictive(visibility, *[d["visibility"] for d in docs])
    if vis == SHARED:
        startups = {d["startup"] for d in docs if d["visibility"] == SHARED} | ({startup} if startup else set())
        if len(startups) > 1:  # shared with two different teams: only the owner and managers may read it
            vis, startup = PRIVATE, None
        else:
            startup = next(iter(startups), None)
    return vis, startup, [d["id"] for d in docs]


def _check_vis(visibility: str) -> None:
    if visibility not in VISIBILITY:
        raise HTTPException(400, f"visibility must be one of {', '.join(VISIBILITY)}.")


# ---- wiki ------------------------------------------------------------------------------------------

# words the extractor can take for a speaker in e-mail headers and minutes ("From: …", "Date: …")
NOT_A_NAME = {"date", "from", "to", "subject", "cc", "bcc", "re", "fwd", "sent", "attendees", "present", "participants",
              "agenda", "note", "notes", "decision", "action", "actions", "risk", "lesson", "summary", "minutes", "update"}


def _pages(scope: access.Scope) -> Dict[str, Dict[str, Any]]:
    return {i: e for i, e in layer.entities_visible(scope).items() if e["name"].strip().lower() not in NOT_A_NAME}


TYPE_LABEL = {"person": "People", "team": "Teams", "system": "Systems", "policy": "Policies",
              "project": "Projects", "topic": "Topics"}


def wiki_index(scope: access.Scope, q: str = "") -> Dict[str, Any]:
    ents = _pages(scope)
    notes = {n["entity_id"] for n in db.rows(
        db.select(db.wiki_notes.c.entity_id).where(access.visibility_clause(scope, db.wiki_notes)))}
    items = []
    for e in ents.values():
        if q and q.lower() not in e["name"].lower() and not any(q.lower() in a.lower() for a in e["aliases"] or []):
            continue
        items.append({"id": e["id"], "name": e["name"], "type": e["type"], "status": e["status"],
                      "documents": len({m["document_id"] for m in e["mentions"]}), "has_note": e["id"] in notes})
    items.sort(key=lambda i: (-i["documents"], i["name"].lower()))
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for i in items:
        groups.setdefault(i["type"], []).append(i)
    return {"total": len(items), "groups": [{"type": t, "label": TYPE_LABEL.get(t, t.title()), "pages": groups[t]}
                                            for t in TYPE_LABEL if t in groups]}


def _latest_note(scope: access.Scope, entity_id: str) -> Optional[Dict[str, Any]]:
    """The newest revision, if the caller may read it (the check is part of the query)."""
    latest = db.select(db.func.max(db.wiki_notes.c.version)).where(db.wiki_notes.c.entity_id == entity_id)
    return db.one(db.select(db.wiki_notes).where(db.and_(
        db.wiki_notes.c.entity_id == entity_id, db.wiki_notes.c.version == latest.scalar_subquery(),
        access.visibility_clause(scope, db.wiki_notes))))


def wiki_page(scope: access.Scope, entity_id: str) -> Dict[str, Any]:
    ents = _pages(scope)
    e = ents.get(entity_id)
    if not e:
        raise HTTPException(404, "No such page.")
    doc_ids = list({m["document_id"] for m in e["mentions"]})
    docs = {d["id"]: d for d in access.documents(scope, ready_only=True, where=[db.documents.c.id.in_(doc_ids)],
                                                 columns=[db.documents.c.id, db.documents.c.title,
                                                          db.documents.c.filename, db.documents.c.doc_date,
                                                          db.documents.c.startup, db.documents.c.visibility])}
    names = [e["name"], *(e["aliases"] or [])]
    pat = re.compile("|".join(re.escape(n) for n in names if n), re.I)
    claims = [c for c in layer.claims(scope, where=[db.claims.c.document_id.in_(list(docs))])
              if pat.search(c["text"]) or pat.search(c["owner"] or "") or pat.search(c["subject"] or "")
              or (e["type"] == "team" and (c["startup"] or "").lower() == e["name"].lower())]
    current_ids = {c["id"] for c in layer.current(claims)}
    by_kind: Dict[str, List[Dict[str, Any]]] = {}
    for c in sorted(claims, key=lambda c: c["effective_date"] or c["date"] or "", reverse=True):
        by_kind.setdefault(c["kind"], []).append({
            "id": c["id"], "text": c["text"], "date": c["effective_date"] or c["date"], "status": c["status"],
            "current": c["id"] in current_ids, "owner": c["owner"], "document_id": c["document_id"],
            "filename": c["filename"], "evidence": c["evidence_span"][:300]})
    # related pages: other visible entities named in the same visible documents
    related: Dict[str, int] = {}
    for other in ents.values():
        if other["id"] == entity_id:
            continue
        shared = {m["document_id"] for m in other["mentions"]} & set(docs)
        if shared:
            related[other["id"]] = len(shared)
    rel = sorted(related.items(), key=lambda kv: -kv[1])[:12]
    roles: Dict[str, int] = {}
    for m in e["mentions"]:
        if m["document_id"] in docs:
            roles[m["role"]] = roles.get(m["role"], 0) + 1
    dated = sorted((d["doc_date"] or "")[:10] for d in docs.values() if d["doc_date"])
    summary = (f"{e['name']} is a {e['type']} named in {len(docs)} document(s) you can read"
               + (f", from {dated[0]} to {dated[-1]}" if dated else "") + ".")
    if e["status"] == "departed":
        summary += " Recorded as departed, from the text of a document."
    return {
        "id": e["id"], "name": e["name"], "type": e["type"], "aliases": e["aliases"] or [], "status": e["status"],
        "status_span": e["status_span"], "summary": summary, "roles": roles,
        "sections": [{"kind": k, "items": v} for k, v in by_kind.items()],
        "documents": sorted(({"id": d["id"], "title": d["title"], "date": (d["doc_date"] or "")[:10],
                              "startup": d["startup"], "visibility": d["visibility"]} for d in docs.values()),
                            key=lambda d: d["date"], reverse=True),
        "related": [{"id": i, "name": ents[i]["name"], "type": ents[i]["type"], "shared_documents": n} for i, n in rel],
        "note": _latest_note(scope, entity_id),
        "generated": "Built from the knowledge layer each time the page opens; nothing on it is written by a model.",
    }


def wiki_save_note(user: Dict[str, Any], entity_id: str, body: str, visibility: str, startup: Optional[str],
                   note: str = "", sources: Iterable[str] = ()) -> Dict[str, Any]:
    scope = access.scope_of(user)
    if entity_id not in _pages(scope):
        raise HTTPException(404, "No such page.")
    _check_vis(visibility)
    visibility, startup, _ = _source_limits(scope, sources, visibility, startup)
    if visibility == SHARED and not startup:
        startup = None
    last = db.scalar(db.select(db.func.max(db.wiki_notes.c.version)).where(db.wiki_notes.c.entity_id == entity_id)) or 0
    row = {"id": db.new_id(), "entity_id": entity_id, "version": int(last) + 1, "body": body.strip(),
           "visibility": visibility, "startup": startup, "owner": user["username"], "note": note[:300],
           "created_at": db.iso()}
    db.insert_row(db.wiki_notes, row)
    return row


def wiki_revisions(scope: access.Scope, entity_id: str) -> List[Dict[str, Any]]:
    return db.rows(db.select(db.wiki_notes).where(db.and_(db.wiki_notes.c.entity_id == entity_id,
                                                          access.visibility_clause(scope, db.wiki_notes)))
                   .order_by(db.wiki_notes.c.version.desc()))


def wiki_rollback(user: Dict[str, Any], entity_id: str, version: int) -> Dict[str, Any]:
    scope = access.scope_of(user)
    old = db.one(db.select(db.wiki_notes).where(db.and_(db.wiki_notes.c.entity_id == entity_id,
                                                        db.wiki_notes.c.version == version,
                                                        access.visibility_clause(scope, db.wiki_notes))))
    if not old:
        raise HTTPException(404, "No such revision.")
    return wiki_save_note(user, entity_id, old["body"], old["visibility"], old["startup"], f"rollback to v{version}")


# ---- FAQ ---------------------------------------------------------------------------------------------

def faqs(scope: access.Scope, q: str = "") -> List[Dict[str, Any]]:
    rows = db.rows(db.select(db.faqs).where(access.visibility_clause(scope, db.faqs))
                   .order_by(db.faqs.c.updated_at.desc()))
    if q.strip():
        qt = _terms(q)
        rows = [r for r in rows if q.lower() in (r["question"] + " " + r["answer"]).lower()
                or _overlap(qt, _terms(r["question"])) >= 0.3]
    return rows


def faq_save(user: Dict[str, Any], question: str, answer: str, visibility: str, startup: Optional[str],
             sources: Iterable[str] = (), tags: Iterable[str] = (), faq_id: Optional[str] = None) -> Dict[str, Any]:
    scope = access.scope_of(user)
    _check_vis(visibility)
    if startup and startup not in access.startup_names(scope):
        raise HTTPException(400, "Unknown startup.")
    visibility, startup, src = _source_limits(scope, sources, visibility, startup)
    now = db.iso()
    vals = {"question": question.strip(), "answer": answer.strip(), "visibility": visibility,
            "startup": startup or None, "sources": src, "tags": [t.strip()[:40] for t in tags if t.strip()][:10],
            "updated_at": now}
    if faq_id:
        faq_get(scope, faq_id)
        db.execute(db.update(db.faqs).where(db.faqs.c.id == faq_id).values(**vals))
        return faq_get(scope, faq_id)
    row = {"id": db.new_id(), "owner": user["username"], "hits": 0, "created_at": now, **vals}
    db.insert_row(db.faqs, row)
    return row


def faq_get(scope: access.Scope, faq_id: str) -> Dict[str, Any]:
    r = db.one(db.select(db.faqs).where(db.and_(db.faqs.c.id == faq_id, access.visibility_clause(scope, db.faqs))))
    if not r:
        raise HTTPException(404, "No such FAQ.")
    return r


def faq_delete(scope: access.Scope, faq_id: str) -> None:
    faq_get(scope, faq_id)
    db.execute(db.delete(db.faqs).where(db.faqs.c.id == faq_id))


def faq_match(scope: access.Scope, question: str, limit: int = 2, threshold: float = 0.45) -> List[Dict[str, Any]]:
    """FAQ entries the caller may read whose question is close to ``question``. Shown next to the
    answer in Ask Echo; the answer itself is unchanged."""
    qt = _terms(question)
    if not qt:
        return []
    scored = []
    for r in db.rows(db.select(db.faqs).where(access.visibility_clause(scope, db.faqs))):
        s = _overlap(qt, _terms(r["question"]) | _terms(" ".join(r["tags"] or [])))
        if s >= threshold:
            scored.append((s, r))
    scored.sort(key=lambda x: -x[0])
    out = []
    for s, r in scored[:limit]:
        db.execute(db.update(db.faqs).where(db.faqs.c.id == r["id"]).values(hits=db.faqs.c.hits + 1))
        out.append({"id": r["id"], "question": r["question"], "answer": r["answer"], "score": round(s, 3),
                    "visibility": r["visibility"], "startup": r["startup"], "sources": r["sources"]})
    return out


# ---- processing queue and per-document timeline ---------------------------------------------------------

STUCK_AFTER = timedelta(minutes=2)
STAGES = ["Queued", "Processing", "Ready", "Failed"]


def _parse(ts: Optional[str]) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(ts) if ts else None
    except ValueError:
        return None


def task_queue(scope: access.Scope) -> Dict[str, Any]:
    docs = access.documents(scope, columns=[
        db.documents.c.id, db.documents.c.title, db.documents.c.filename, db.documents.c.stage,
        db.documents.c.error, db.documents.c.created_at, db.documents.c.run_id, db.documents.c.startup,
        db.documents.c.visibility, db.documents.c.owner], order_by=db.documents.c.created_at.desc())
    run_ids = [d["run_id"] for d in docs if d["run_id"]]
    runs = {r["id"]: r for r in db.rows(db.select(db.runs.c.id, db.runs.c.status, db.runs.c.started_at,
                                                  db.runs.c.ended_at, db.runs.c.duration_ms, db.runs.c.steps)
                                        .where(db.runs.c.id.in_(run_ids)))} if run_ids else {}
    now = datetime.now(timezone.utc)
    counts = {s: 0 for s in STAGES}
    items = []
    for d in docs:
        counts[d["stage"]] = counts.get(d["stage"], 0) + 1
        r = runs.get(d["run_id"]) or {}
        started = _parse(r.get("started_at") or d["created_at"])
        stuck = d["stage"] in ("Queued", "Processing") and started is not None and now - started > STUCK_AFTER
        steps = r.get("steps") or []
        cur = next((s["name"] for s in steps if s.get("status") == "running"), None)
        if d["stage"] in ("Ready",) and not stuck:
            continue  # finished work stays in the Library; the queue shows what is open or failed
        items.append({**d, "stuck": stuck, "current_step": cur, "steps": steps, "run_status": r.get("status"),
                      "age_s": int((now - started).total_seconds()) if started else None})
    recent = [{"id": d["id"], "title": d["title"], "created_at": d["created_at"],
               "duration_ms": (runs.get(d["run_id"]) or {}).get("duration_ms")} for d in docs if d["stage"] == "Ready"][:10]
    return {"counts": counts, "stuck": sum(1 for i in items if i["stuck"]), "items": items, "recent": recent,
            "stuck_after_s": int(STUCK_AFTER.total_seconds())}


def document_timeline(scope: access.Scope, doc_id: str) -> Dict[str, Any]:
    d = access.document(scope, doc_id)
    runs = db.rows(db.select(db.runs).where(db.runs.c.experiment == "ingestion")
                   .where(db.runs.c.id == d["run_id"])) if d.get("run_id") else []
    r = runs[0] if runs else None
    return {"document_id": doc_id, "stage": d["stage"], "error": d.get("error") or "",
            "original_language": d.get("original_language"),
            "run": {k: r[k] for k in ("id", "status", "started_at", "ended_at", "duration_ms")} if r else None,
            "steps": (r or {}).get("steps") or []}


# ---- chat fork and rewind ---------------------------------------------------------------------------------

def fork_conversation(user: Dict[str, Any], conv_id: str, message_id: str, include: bool = True) -> Dict[str, Any]:
    from . import ask as ask_mod

    c = ask_mod.conversation(user, conv_id)  # 404 unless the caller owns it
    msgs = c["messages"]
    idx = next((i for i, m in enumerate(msgs) if m["id"] == message_id), None)
    if idx is None:
        raise HTTPException(404, "No such message in this conversation.")
    keep = msgs[: idx + 1] if include else msgs[:idx]
    now = db.iso()
    new_id = db.new_id()
    title = (c["title"] if include or idx else "New conversation")[:280]
    db.insert_row(db.conversations, {"id": new_id, "username": user["username"],
                                     "title": f"{title} (fork)"[:300], "created_at": now, "updated_at": now})
    if keep:
        db.insert_many(db.messages, [{"id": db.new_id(), "conversation_id": new_id, "role": m["role"],
                                      "content": m["content"], "meta": m["meta"] or {}, "created_at": m["created_at"]}
                                     for m in keep])
    db.insert_row(db.conversation_forks, {"id": db.new_id(), "conversation_id": new_id, "parent_id": conv_id,
                                          "from_message_id": message_id, "username": user["username"],
                                          "created_at": now})
    return {"conversation_id": new_id, "copied": len(keep), "parent_id": conv_id}


def lineage(user: Dict[str, Any], conv_id: str) -> Dict[str, Any]:
    f = db.one(db.select(db.conversation_forks).where(db.and_(
        db.conversation_forks.c.conversation_id == conv_id, db.conversation_forks.c.username == user["username"])))
    children = db.rows(db.select(db.conversation_forks.c.conversation_id).where(db.and_(
        db.conversation_forks.c.parent_id == conv_id, db.conversation_forks.c.username == user["username"])))
    return {"parent_id": f["parent_id"] if f else None, "from_message_id": f["from_message_id"] if f else None,
            "forks": [c["conversation_id"] for c in children]}


# ---- experiments (MLflow-style views over the runs table) ------------------------------------------------

def _numeric(d: Dict[str, Any]) -> Dict[str, float]:
    return {k: float(v) for k, v in (d or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def experiments() -> Dict[str, Any]:
    out = []
    for e in tracking.experiment_summary():
        rs = db.rows(db.select(db.runs.c.metrics, db.runs.c.params).where(db.runs.c.experiment == e["name"])
                     .order_by(db.runs.c.started_at.desc()).limit(200))
        mkeys: Dict[str, int] = {}
        pkeys: Dict[str, int] = {}
        for r in rs:
            for k in _numeric(r["metrics"]):
                mkeys[k] = mkeys.get(k, 0) + 1
            for k in (r["params"] or {}):
                pkeys[k] = pkeys.get(k, 0) + 1
        out.append({**e, "metric_keys": sorted(mkeys, key=lambda k: -mkeys[k])[:30],
                    "param_keys": sorted(pkeys, key=lambda k: -pkeys[k])[:30]})
    mirrored = db.rows(db.select(db.runs.c.mlflow_status, db.func.count().label("n")).group_by(db.runs.c.mlflow_status))
    return {"experiments": out, "mirror": mirror_status(), "mirror_counts": {
        (r["mlflow_status"] or "not mirrored")[:60]: r["n"] for r in mirrored}}


def metric_series(experiment: str, metric: str, limit: int = 200) -> List[Dict[str, Any]]:
    rs = db.rows(db.select(db.runs.c.id, db.runs.c.name, db.runs.c.started_at, db.runs.c.metrics, db.runs.c.status)
                 .where(db.runs.c.experiment == experiment).order_by(db.runs.c.started_at.desc()).limit(limit))
    pts = [{"run_id": r["id"], "name": r["name"], "at": r["started_at"], "status": r["status"],
            "value": _numeric(r["metrics"]).get(metric)} for r in rs]
    return [p for p in reversed(pts) if p["value"] is not None]


def compare_runs(ids: List[str]) -> Dict[str, Any]:
    ids = [i for i in dict.fromkeys(ids) if i][:8]
    rs = {r["id"]: r for r in db.rows(db.select(db.runs).where(db.runs.c.id.in_(ids)))}
    runs = [rs[i] for i in ids if i in rs]
    pk = sorted({k for r in runs for k in (r["params"] or {})})
    mk = sorted({k for r in runs for k in _numeric(r["metrics"])})
    return {"runs": [{k: r[k] for k in ("id", "name", "experiment", "status", "started_at", "duration_ms", "user")}
                     for r in runs],
            "params": [{"key": k, "values": [(r["params"] or {}).get(k) for r in runs],
                        "differs": len({str((r["params"] or {}).get(k)) for r in runs}) > 1} for k in pk],
            "metrics": [{"key": k, "values": [_numeric(r["metrics"]).get(k) for r in runs]} for k in mk]}


def mirror_status() -> Dict[str, Any]:
    """Configuration of the MLflow mirror, without contacting it and without any secret."""
    from .config import get_settings

    s = get_settings()
    uri = s.MLFLOW_TRACKING_URI
    host = re.sub(r"^https?://", "", uri).split("/")[0].split("@")[-1] if uri else ""
    auth = "token" if s.MLFLOW_TRACKING_TOKEN else "username and password" if s.MLFLOW_TRACKING_USERNAME else "none"
    kind = ("DagsHub" if "dagshub" in host else "Databricks" if "databricks" in host
            else "MLflow server" if host else "")
    return {"configured": bool(uri), "enabled": tracking.mlflow_configured(), "host": host, "kind": kind,
            "auth": auth, "experiment_prefix": s.MLFLOW_EXPERIMENT_PREFIX}
