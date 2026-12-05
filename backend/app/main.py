"""TRIVORA API — FastAPI app served by uvicorn locally and by Vercel's Python runtime."""

from __future__ import annotations

import csv
import io
import json
import threading
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from . import db, evaluate, governance, knowledge, learn, overview, review, tracking
from .config import VERSION, get_settings
from .governance import audit_event, log
from .models import (AskRequest, CourseCreate, DecideRequest, DejaVuRequest, IngestTextRequest, LoginRequest,
                     PasswordChange, ProgressRequest, SettingsUpdate, UserCreate, UserUpdate)
from .ruleset import policy
from .security import (MAX_FAILED, authenticate, current_user, hash_password, make_token, public_user, require,
                       verify_password)

settings = get_settings()
app = FastAPI(title="TRIVORA API", version=VERSION,
              description="Incubation Hub knowledge base, institutional memory and déjà vu radar")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"])

_ready = threading.Event()
_ready_lock = threading.Lock()


def ensure_ready() -> None:
    """Create tables and load demo data once per process (serverless cold starts included)."""
    if _ready.is_set():
        return
    with _ready_lock:
        if _ready.is_set():
            return
        db.get_engine()
        if settings.AUTO_SEED_DEMO and db.count(db.users) == 0:
            from .seed import seed
            seed()
        _ready.set()


@app.middleware("http")
async def _init(request: Request, call_next):
    if request.url.path.startswith("/api") and request.url.path not in {"/api/health"}:
        from starlette.concurrency import run_in_threadpool
        await run_in_threadpool(ensure_ready)
    return await call_next(request)


@app.exception_handler(ValueError)
async def _value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


Analyst = Depends(require("analyst"))
Member = Depends(require("analyst", "learner"))
Admin = Depends(require("admin"))
Anyone = Depends(current_user)


# ---- public ---------------------------------------------------------------

@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "service": "trivora", "version": VERSION}


@app.get("/api/meta")
def meta() -> Dict[str, Any]:
    return {
        "app": settings.APP_NAME, "org": settings.ORG_NAME, "unit": settings.ORG_UNIT, "version": VERSION,
        "database": db.backend_label(), "ephemeral": settings.is_ephemeral_store,
        "demo_logins": [{"workspace": "workspace", "username": "mentor", "role": "Program Analyst"},
                        {"workspace": "workspace", "username": "founder", "role": "Founder / Learner"},
                        {"workspace": "admin", "username": "admin", "role": "Administrator"}]
        if settings.AUTO_SEED_DEMO else [],
        "demo_password": "trivora2026" if settings.AUTO_SEED_DEMO else None,
        "llm": {"label": settings.GEMMA_MODEL_NAME if (settings.llm_configured and governance.setting("llm_enabled"))
                else "cue-based extractor", "ok": bool(settings.llm_configured and governance.setting("llm_enabled"))},
        "lockout": f"After {MAX_FAILED} failed attempts the account is locked for 5 minutes.",
    }


@app.post("/api/auth/login")
def login(body: LoginRequest) -> Dict[str, Any]:
    u = authenticate(body.username, body.password, body.workspace)
    return {"token": make_token(u), "user": public_user(u)}


@app.get("/api/auth/me")
def me(user=Anyone) -> Dict[str, Any]:
    return public_user(user)


@app.post("/api/auth/logout")
def logout(user=Anyone) -> Dict[str, str]:
    audit_event(user["username"], user["role"], "Signed out")
    return {"ok": "signed out"}


@app.post("/api/auth/password")
def change_password(body: PasswordChange, user=Anyone) -> Dict[str, str]:
    if not verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(400, "The current password is not right.")
    db.execute(db.update(db.users).where(db.users.c.id == user["id"]).values(password_hash=hash_password(body.new_password)))
    audit_event(user["username"], user["role"], "Password changed", user["username"])
    return {"ok": "Password changed."}


@app.get("/api/profile")
def profile(user=Anyone) -> Dict[str, Any]:
    return {
        "user": public_user(user),
        "signins": db.rows(db.select(db.signins).where(db.signins.c.username == user["username"])
                           .order_by(db.signins.c.id.desc()).limit(15)),
        "activity": db.rows(db.select(db.audit).where(db.audit.c.username == user["username"])
                            .order_by(db.audit.c.seq.desc()).limit(25)),
    }


@app.put("/api/profile/prefs")
def save_prefs(prefs: Dict[str, Any], user=Anyone) -> Dict[str, Any]:
    merged = {**(user.get("prefs") or {}), **prefs}
    db.execute(db.update(db.users).where(db.users.c.id == user["id"]).values(prefs=merged))
    return merged


@app.get("/api/notifications")
def notifications(user=Anyone) -> Dict[str, Any]:
    if user["role"] == "admin":
        failed = db.count(db.runs, db.runs.c.status == "FAILED")
        warn = db.count(db.syslog, db.syslog.c.level.in_(["WARN", "ERROR"]))
        return {"count": failed, "items": [{"text": f"{failed} failed run(s) in Flow Track", "to": "flow"}] if failed else [],
                "warnings": warn}
    cases = review.list_cases("open") if user["role"] == "analyst" else []
    items = [{"text": f"{c['ref']} · {c['trigger_label']} · {c['title'][:70]}", "to": f"review/{c['id']}"} for c in cases[:8]]
    return {"count": len(cases), "items": items}


# ---- workspace ------------------------------------------------------------

@app.get("/api/home")
def home(user=Member) -> Dict[str, Any]:
    return overview.home(user)


@app.get("/api/dashboard")
def dashboard(days: Optional[int] = 365, space: Optional[str] = None, trend: str = "month", user=Member):
    return overview.dashboard(days if days and days > 0 else None, space or None, trend)


@app.get("/api/dashboard/export")
def dashboard_export(user=Member) -> Response:
    mems = db.rows(db.select(db.memories.c.memory_date, db.memories.c.project_name, db.memories.c.team_name,
                             db.memories.c.memory_type, db.memories.c.status, db.memories.c.confidence_score,
                             db.memories.c.verified, db.memories.c.summary, db.memories.c.rationale_or_constraint)
                   .order_by(db.memories.c.memory_date.desc()))
    return _csv(mems, "trivora-memories.csv")


def _csv(rows_: list, filename: str) -> Response:
    buf = io.StringIO()
    if rows_:
        w = csv.DictWriter(buf, fieldnames=list(rows_[0].keys()))
        w.writeheader()
        for r in rows_:
            w.writerow({k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in r.items()})
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _ingest_guard(fn):
    try:
        return fn()
    except HTTPException:
        raise
    except ValueError as exc:
        latest = tracking.list_runs("ingestion", 1)
        if latest and latest[0]["status"] == "FAILED":
            db.execute(db.update(db.documents).where(db.documents.c.run_id == latest[0]["id"]).values(stage="Failed"))
        log("WARN", "pipeline", str(exc))
        raise HTTPException(422, {"message": str(exc), "run_id": latest[0]["id"] if latest else None})


@app.post("/api/ingest")
async def ingest_file(file: UploadFile = File(...), title: Optional[str] = Form(None),
                      project_name: str = Form(...), team_name: str = Form(...),
                      author: str = Form("Program Team"), doc_date: Optional[str] = Form(None), user=Analyst):
    data = await file.read()
    if not data:
        raise HTTPException(400, "The file is empty.")
    if len(data) > 4_000_000:
        raise HTTPException(413, "Files up to 4 MB (the hosting limit for one upload).")
    try:
        when = datetime.fromisoformat(doc_date.replace("Z", "+00:00")) if doc_date else db.utc_now()
    except ValueError:
        when = db.utc_now()
    from starlette.concurrency import run_in_threadpool
    from .pipeline import run_ingestion

    def go():
        return _ingest_guard(lambda: run_ingestion(
            title=title or file.filename or "Uploaded document", project_name=project_name, team_name=team_name,
            author=author, doc_date=when, filename=file.filename or "upload.txt", user=user, file_bytes=data))
    return await run_in_threadpool(go)


@app.post("/api/ingest/text")
def ingest_text(body: IngestTextRequest, user=Analyst):
    from .pipeline import run_ingestion

    return _ingest_guard(lambda: run_ingestion(
        title=body.title, project_name=body.project_name, team_name=body.team_name, author=body.author,
        doc_date=body.doc_date or db.utc_now(), filename=f"{body.title[:50]}.txt", user=user, text=body.content,
        source_type=body.source_type))


@app.get("/api/documents")
def documents(user=Member):
    docs = db.rows(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.filename, db.documents.c.source_type,
                             db.documents.c.project_name, db.documents.c.team_name, db.documents.c.original_language,
                             db.documents.c.doc_date, db.documents.c.created_at, db.documents.c.stage,
                             db.documents.c.run_id, db.documents.c.uploaded_by)
                   .order_by(db.documents.c.created_at.desc()))
    counts = {}
    for m in db.rows(db.select(db.memories.c.document_id)):
        counts[m["document_id"]] = counts.get(m["document_id"], 0) + 1
    runs = {r["id"]: r for r in db.rows(db.select(db.runs.c.id, db.runs.c.status, db.runs.c.duration_ms, db.runs.c.steps)
                                        .where(db.runs.c.experiment == "ingestion"))}
    for d in docs:
        d["memories"] = counts.get(d["id"], 0)
        r = runs.get(d["run_id"])
        d["run_status"] = r["status"] if r else None
        d["duration_ms"] = r["duration_ms"] if r else None
        d["ocr"] = next((s["status"] for s in (r["steps"] if r else []) if s["name"] == "Parse / OCR"), None)
    stage_counts: Dict[str, int] = {}
    for r in runs.values():
        for s in r["steps"] or []:
            key = f"{s['name']}:{s['status']}"
            stage_counts[key] = stage_counts.get(key, 0) + 1
    return {"documents": docs, "stage_counts": stage_counts}


@app.get("/api/documents/{doc_id}")
def document(doc_id: str, user=Member):
    return learn.article(doc_id)


@app.get("/api/review")
def review_list(state: str = "open", q: str = "", trigger: str = "", user=Analyst):
    cases = review.list_cases(state, q, trigger)
    return {"cases": cases, "counts": {s: db.count(db.proposals, db.proposals.c.state == s)
                                       for s in ("open", "need_info", "confirmed", "rejected", "closed")}}


@app.get("/api/review/trail")
def review_trail(reviewer: str = "", decision: str = "", user=Member):
    return review.decision_trail(reviewer, decision)


@app.get("/api/review/trail/export")
def review_trail_export(user=Member) -> Response:
    return _csv(review.decision_trail(), "trivora-decision-trail.csv")


@app.get("/api/review/{pid}")
def review_case(pid: str, user=Member):
    return review.case_detail(pid)


@app.post("/api/review/{pid}/decide")
def review_decide(pid: str, body: DecideRequest, user=Anyone):
    return review.decide(pid, body.decision, body.note, user)


@app.post("/api/review/undo")
def review_undo(user=Analyst):
    return review.undo_last(user)


@app.post("/api/deja-vu")
def deja_vu(body: DejaVuRequest, user=Member):
    return knowledge.deja_vu(body.query_text, body.current_project, body.top_k, user)


@app.post("/api/ask")
def ask(body: AskRequest, user=Member):
    return knowledge.ask(body, user)


@app.get("/api/graph")
def graph(user=Member):
    from .hipporag import graph_snapshot

    mems = db.rows(db.select(db.memories))
    titles = {d["id"]: d["title"] for d in db.rows(db.select(db.documents.c.id, db.documents.c.title))}
    for m in mems:
        m.pop("embedding", None)
        m["doc_title"] = titles.get(m["document_id"], "")
    pending = db.rows(db.select(db.proposals).where((db.proposals.c.kind == "evolution") &
                                                    db.proposals.c.state.in_(["open", "need_info"])))
    return {"nodes": mems, "edges": db.rows(db.select(db.edges)), "pending": pending, "hipporag": graph_snapshot()}


@app.get("/api/search")
def search(q: str, user=Member):
    ql = q.lower().strip()
    if len(ql) < 2:
        return {"articles": [], "memories": [], "spaces": []}
    docs = [d for d in db.rows(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.project_name,
                                         db.documents.c.translated_text))
            if ql in d["title"].lower() or ql in d["translated_text"].lower()][:8]
    for d in docs:
        d.pop("translated_text")
    mems = [m for m in db.rows(db.select(db.memories.c.id, db.memories.c.summary, db.memories.c.project_name,
                                         db.memories.c.document_id, db.memories.c.memory_type))
            if ql in m["summary"].lower()][:8]
    spaces = [s["name"] for s in learn.spaces() if ql in s["name"].lower()]
    return {"articles": docs, "memories": mems, "spaces": spaces}


# ---- learn ----------------------------------------------------------------

@app.get("/api/learn/spaces")
def learn_spaces(user=Member):
    return learn.spaces()


@app.get("/api/learn/spaces/{name}")
def learn_space(name: str, user=Member):
    return learn.space(name)


@app.get("/api/learn/courses")
def learn_courses(user=Member):
    return learn.list_courses(user["username"])


@app.post("/api/learn/courses")
def learn_course_create(body: CourseCreate, user=Analyst):
    return learn.create_course(body.model_dump(), user)


@app.get("/api/learn/courses/{cid}")
def learn_course(cid: str, user=Member):
    return learn.course(cid, user["username"])


@app.post("/api/learn/courses/{cid}/progress")
def learn_progress(cid: str, body: ProgressRequest, user=Member):
    return learn.record_progress(cid, body.lesson_id, body.answer, user)


@app.get("/api/ruleset")
def ruleset(user=Anyone):
    return policy()


# ---- administration ------------------------------------------------------

@app.get("/api/admin/engines")
def admin_engines(user=Admin):
    return overview.engines()


@app.post("/api/admin/engines/check")
def admin_check(user=Admin):
    from .analyzer import GemmaClient
    from .embeddings import EmbeddingAdapter, EmbeddingUnavailable

    out: Dict[str, Any] = {}
    g = GemmaClient()
    if g.is_configured:
        txt = g.generate_text("Reply with OK.", "ping")
        out["extractor"] = {"ok": bool(txt), "detail": "answered" if txt else "no answer"}
    else:
        out["extractor"] = {"ok": None, "detail": "not configured — cue-based extractor in use"}
    try:
        EmbeddingAdapter().embed_text("connection check")
        out["embeddings"] = {"ok": True, "detail": EmbeddingAdapter().signature}
    except EmbeddingUnavailable as exc:
        out["embeddings"] = {"ok": False, "detail": str(exc)}
    out["tracking"] = tracking.check_mlflow()
    audit_event(user["username"], user["role"], "Connections checked", "", "",
                ", ".join(f"{k}: {v.get('ok', v.get('state'))}" for k, v in out.items()))
    log("INFO", "engines", f"Connection check: {out}")
    return out


@app.get("/api/admin/runs")
def admin_runs(experiment: Optional[str] = None, limit: int = 100, user=Admin):
    return {"experiments": tracking.experiment_summary(), "runs": tracking.list_runs(experiment, limit),
            "mlflow": tracking.check_mlflow() if settings.MLFLOW_TRACKING_URI else {"state": "local"}}


@app.get("/api/admin/runs/{run_id}")
def admin_run(run_id: str, user=Admin):
    r = tracking.get_run(run_id)
    if not r:
        raise HTTPException(404, "No such run.")
    r["documents"] = db.rows(db.select(db.documents.c.id, db.documents.c.title).where(db.documents.c.run_id == run_id))
    r["proposals"] = db.rows(db.select(db.proposals.c.id, db.proposals.c.ref, db.proposals.c.trigger,
                                       db.proposals.c.state).where(db.proposals.c.run_id == run_id))
    return r


@app.post("/api/admin/evaluate")
def admin_evaluate(user=Admin):
    return evaluate.run_evaluation(user)


@app.get("/api/admin/settings")
def admin_settings(user=Admin):
    return {"values": governance.get_settings_values(), "defaults": governance.DEFAULT_SETTINGS,
            "help": governance.SETTING_HELP, "ruleset": policy()}


@app.put("/api/admin/settings")
def admin_settings_save(body: SettingsUpdate, user=Admin):
    return {"values": governance.update_settings(body.values, user)}


@app.get("/api/admin/syslog")
def admin_syslog(level: Optional[str] = None, user=Admin):
    return governance.recent_syslog(300, level)


@app.get("/api/admin/audit")
def admin_audit(username: str = "", action: str = "", days: int = 0, user=Admin):
    stmt = db.select(db.audit).order_by(db.audit.c.seq.desc())
    if username:
        stmt = stmt.where(db.audit.c.username == username)
    if action:
        stmt = stmt.where(db.audit.c.action == action)
    if days:
        from datetime import timedelta
        stmt = stmt.where(db.audit.c.at >= db.iso(db.utc_now() - timedelta(days=days)))
    entries = db.rows(stmt.limit(500))
    return {"entries": entries, "chain": governance.verify_chain(),
            "users": sorted({r["username"] for r in db.rows(db.select(db.audit.c.username))}),
            "actions": sorted({r["action"] for r in db.rows(db.select(db.audit.c.action))})}


@app.get("/api/admin/audit/verify")
def admin_audit_verify(user=Admin):
    return governance.verify_chain()


@app.get("/api/admin/audit/export")
def admin_audit_export(user=Admin) -> Response:
    return _csv(db.rows(db.select(db.audit).order_by(db.audit.c.seq)), "trivora-audit-log.csv")


@app.get("/api/admin/users")
def admin_users(user=Admin):
    return [public_user(u) for u in db.rows(db.select(db.users).order_by(db.users.c.created_at))]


@app.post("/api/admin/users")
def admin_user_create(body: UserCreate, user=Admin):
    if db.one(db.select(db.users).where(db.func.lower(db.users.c.username) == body.username.lower())):
        raise HTTPException(409, "That username is taken.")
    u = {"id": db.new_id(), "username": body.username.lower(), "full_name": body.full_name, "email": body.email,
         "role": body.role, "password_hash": hash_password(body.password), "active": True, "failed_attempts": 0,
         "created_at": db.iso(), "prefs": {}}
    db.insert_row(db.users, u)
    audit_event(user["username"], user["role"], "User created", u["username"], "", body.role)
    return public_user(u)


@app.patch("/api/admin/users/{uid}")
def admin_user_update(uid: str, body: UserUpdate, user=Admin):
    u = db.one(db.select(db.users).where(db.users.c.id == uid))
    if not u:
        raise HTTPException(404, "No such user.")
    if u["id"] == user["id"] and (body.active is False or (body.role and body.role != "admin")):
        raise HTTPException(409, "You cannot disable or demote your own account.")
    values: Dict[str, Any] = {}
    if body.role and body.role != u["role"]:
        values["role"] = body.role
        audit_event(user["username"], user["role"], "Role changed", u["username"], u["role"], body.role)
    if body.active is not None and body.active != u["active"]:
        values["active"] = body.active
        audit_event(user["username"], user["role"], "Account " + ("enabled" if body.active else "disabled"),
                    u["username"], "Active" if u["active"] else "Disabled", "Active" if body.active else "Disabled")
    if body.full_name:
        values["full_name"] = body.full_name
    if body.reset_password:
        values.update(password_hash=hash_password(body.reset_password), failed_attempts=0, locked_until=None)
        audit_event(user["username"], user["role"], "Password reset", u["username"])
    if values:
        db.execute(db.update(db.users).where(db.users.c.id == uid).values(**values))
    return public_user(db.one(db.select(db.users).where(db.users.c.id == uid)))


@app.get("/api/admin/data")
def admin_data(user=Admin):
    return overview.data_overview()


@app.post("/api/admin/data/reindex")
def admin_reindex(user=Admin):
    from .embeddings import EmbeddingAdapter, EmbeddingUnavailable
    from .hipporag import build_graph

    emb = EmbeddingAdapter()
    with tracking.tracked("maintenance", "Re-index vectors", user["username"], {"signature": emb.signature}) as run:
        with run.step("Re-embed") as st:
            stale = db.rows(db.select(db.memories.c.id, db.memories.c.summary, db.memories.c.rationale_or_constraint)
                            .where((db.memories.c.embed_signature != emb.signature) | db.memories.c.embedding.is_(None)))
            done, failed = 0, 0
            for m in stale:
                try:
                    v = emb.embed_text(f"{m['summary']}. {m['rationale_or_constraint']}")
                    db.execute(db.update(db.memories).where(db.memories.c.id == m["id"]).values(
                        embedding=v, embed_signature=emb.signature))
                    done += 1
                except EmbeddingUnavailable:
                    failed += 1
            st["detail"] = f"{done} re-embedded · {failed} failed"
            st["status"] = "failed" if failed else "completed"
        with run.step("Rebuild graph") as st:
            g = build_graph(governance.setting("synonym_threshold"), force=True)
            st["counts"] = g.stats()
        run.log_metrics({"reembedded": done, "failed": failed})
    audit_event(user["username"], user["role"], "Vectors re-indexed", "", "", f"{done} re-embedded, {failed} failed")
    return {"reembedded": done, "failed": failed, "run_id": run.id}


@app.get("/api/admin/data/export")
def admin_export(user=Admin) -> Response:
    payload = {t.name: db.rows(db.select(t)) for t in db.ALL_TABLES if t.name not in {"users", "signins"}}
    for m in payload["memories"]:
        m.pop("embedding", None)
    audit_event(user["username"], user["role"], "Data exported", "", "", ", ".join(f"{k}: {len(v)}" for k, v in payload.items()))
    return Response(json.dumps(payload, ensure_ascii=False, indent=1), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="trivora-export.json"'})


@app.post("/api/admin/data/reseed")
def admin_reseed(user=Admin):
    from .seed import seed

    with tracking.tracked("maintenance", "Reload demo data", user["username"]) as run:
        with run.step("Wipe & seed") as st:
            out = seed(force=True)
            st["counts"] = {k: v for k, v in out.items() if isinstance(v, int)}
    return out
