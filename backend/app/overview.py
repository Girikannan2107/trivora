"""Dashboard numbers (always computed in the caller's scope) and engine status for administrators."""

from __future__ import annotations

import os
from collections import Counter
from typing import Any, Dict, List

from . import access, db, llm, retrieval, review, tracking
from .config import VERSION, get_settings
from .embeddings import Embedder, EmbeddingUnavailable


def dashboard(user: Dict[str, Any]) -> Dict[str, Any]:
    scope = access.scope_of(user)
    docs = access.documents(scope, columns=[db.documents.c.id, db.documents.c.title, db.documents.c.startup,
                                            db.documents.c.doc_date, db.documents.c.created_at,
                                            db.documents.c.visibility, db.documents.c.stage,
                                            db.documents.c.source_type, db.documents.c.owner])
    mems = access.memories(scope)
    kinds = Counter(m["kind"] for m in mems)
    by_startup = Counter(d["startup"] or "Hub" for d in docs if d["stage"] == "Ready")
    startups = db.rows(db.select(db.startups).order_by(db.startups.c.name))
    disc = db.rows(db.select(db.discoveries.c.id, db.discoveries.c.feedback, db.discoveries.c.verdict)
                   .where(db.discoveries.c.recipient == user["username"]))
    unread = db.count(db.notifications, db.notifications.c.username == user["username"],
                      db.notifications.c.read == False)  # noqa: E712
    timeline = sorted((m for m in mems if m["kind"] in ("decision", "stop", "change", "solution")),
                      key=lambda m: m["valid_from"] or "", reverse=True)[:8]
    titles = {d["id"]: d["title"] for d in docs}
    month = Counter((d["doc_date"] or "")[:7] for d in docs if d["doc_date"])
    out = {
        "user": {"name": user["full_name"], "role": user["role"], "startups": user.get("startups") or []},
        "counts": {
            "documents": sum(1 for d in docs if d["stage"] == "Ready"),
            "failed": sum(1 for d in docs if d["stage"] == "Failed"),
            "decisions": kinds.get("decision", 0), "issues": kinds.get("issue", 0),
            "solutions": kinds.get("solution", 0), "lessons_extracted": kinds.get("lesson", 0),
            "superseded": sum(1 for m in mems if m["status"] == "superseded"),
            "contested": sum(1 for m in mems if m["status"] == "contested"),
            "cemetery": db.count(db.cemetery, access.cemetery_clause(scope)),
            "lessons": db.count(db.lessons, access.lessons_clause(scope), db.lessons.c.status == "published"),
            "discoveries": sum(1 for d in disc if d["verdict"] == "applicable"),
            "unread": unread,
        },
        "kinds": dict(kinds),
        "by_startup": [{"startup": s["name"], "cohort": s["cohort"], "sector": s["sector"], "status": s["status"],
                        "documents": by_startup.get(s["name"], 0)} for s in startups]
        + [{"startup": "Hub", "cohort": "", "sector": "Programme-wide", "status": "active",
            "documents": by_startup.get("Hub", 0)}],
        "by_month": [{"month": k, "documents": v} for k, v in sorted(month.items())],
        "recent_documents": sorted(docs, key=lambda d: d["created_at"], reverse=True)[:6],
        "recent_memory": [{**m, "title": titles.get(m["document_id"])} for m in timeline],
        "discovery_feedback": {"useful": sum(1 for d in disc if d["feedback"] == "useful"),
                               "not_useful": sum(1 for d in disc if d["feedback"] == "not_useful")},
    }
    if scope.all_access:
        out["review"] = review.counts()
    return out


def engines() -> Dict[str, Any]:
    s = get_settings()
    emb = Embedder()
    try:
        if emb.semantic:
            emb.embed_one("health check", query=True)
            emb_state = {"state": "connected", "detail": f"{emb.signature}"}
        else:
            emb_state = {"state": "fallback", "detail": "Local hashing encoder (set EMBEDDING_API_KEY for Gemini)."}
    except EmbeddingUnavailable as exc:
        emb_state = {"state": "unreachable", "detail": str(exc)[:200]}
    signatures = Counter(r["embed_signature"] for r in db.rows(db.select(db.chunks.c.embed_signature)))
    return {
        "version": VERSION,
        "database": {"state": "connected", "detail": db.backend_label(), "ephemeral": s.is_ephemeral_store,
                     "round_trip_ms": db.round_trip_ms(), "server_region": os.environ.get("VERCEL_REGION", "")},
        "llm": llm.check(),
        "embeddings": {**emb_state, "chunk_signatures": dict(signatures), "current": emb.signature,
                       "stale": sum(v for k, v in signatures.items() if k != emb.signature)},
        "translator": {"state": "configured" if s.translator_configured else "off",
                       "detail": s.TRANSLATOR_PROVIDER if s.translator_configured else
                       "Indic documents keep their original text (no translator configured)."},
        "mlflow": tracking.check_mlflow(),
        "retrieval": {"state": "ready", "detail": "BM25 + vector + graph (PPR), fused with RRF"},
        "rules": _rules_state(),
        "platform": {"vercel": bool(__import__("os").environ.get("VERCEL"))},
        "llm_usage": llm.usage_summary(),
    }


def _rules_state() -> Dict[str, Any]:
    """R1–R6 and what they did on the most recent ingestion that ran them (read from the run record)."""
    from . import rules

    last = None
    for r in tracking.list_runs("ingestion", 20):
        step = next((st for st in (r.get("steps") or []) if st.get("name") == "rules"), None)
        if step:
            last = {"run": r["name"], "at": r["started_at"], "status": step["status"], "detail": step["detail"]}
            break
    return {"state": "ready", "detail": (f"Last run: {last['detail']}" if last else "No ingestion has run the rules yet."),
            "rules": rules.policy()["rules"], "last": last}


def data_overview() -> Dict[str, Any]:
    return {"tables": {t.name: db.count(t) for t in db.ALL_TABLES}, "database": db.backend_label(),
            "graph": retrieval.build_index(access.SYSTEM).stats()}


def graph(user: Dict[str, Any], startup: str = "") -> Dict[str, Any]:
    """Visible knowledge units and their links, for the memory map."""
    scope = access.scope_of(user)
    where = [db.memories.c.startup == startup] if startup else []
    mems = access.memories(scope, where=where)
    ids = {m["id"] for m in mems}
    nodes: List[Dict[str, Any]] = [{"id": m["id"], "kind": m["kind"], "label": m["statement"][:90],
                                    "startup": m["startup"], "status": m["status"], "date": m["valid_from"]}
                                   for m in mems]
    links = [{"source": e["source_id"], "target": e["target_id"], "relation": e["relation"]}
             for e in access.edges(scope) if e["source_id"] in ids and e["target_id"] in ids]
    return {"nodes": nodes, "links": links}
