"""Echo API — organisational memory for a college incubation hub.

Served by Vercel's Python runtime (``api/index.py``) in production, and by uvicorn locally or in
Docker. Every knowledge read goes through :mod:`app.access`, so the caller's
visibility scope is applied in SQL before retrieval, discovery, graph expansion or any LLM call.

Sessions travel in an HttpOnly ``echo_session`` cookie (or, for scripts and tests, in the
``X-Echo-Session`` header).
"""

from __future__ import annotations

import csv
import io
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from . import (access, features, hub, layer, ask as ask_mod, cemetery, db, discovery, governance, memory, memorymap, overview, pipeline, retrieval,
               review, tracking)
from .config import VERSION, get_settings
from .governance import audit_event, log
from .security import (MAX_FAILED, ROLE_LABELS, SESSION_COOKIE, authenticate, current_user, hash_password,
                       make_token, public_user, require, verify_password)

settings = get_settings()
app = FastAPI(title="Echo API", version=VERSION,
              description="Organisational memory for a college incubation hub: Ask Echo, Forgotten Knowledge "
                          "Discovery, Knowledge Cemetery, decision timeline.")
if settings.cors_origins_list:
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

_ready = threading.Event()
_ready_lock = threading.Lock()


class StartupConfigError(RuntimeError):
    """A setting the operator must fix. The message names settings only, never values."""


def ensure_ready(budget_s: float = 40.0) -> None:
    """Create tables and load the SAMPLE dataset once per process (serverless cold starts included).
    Loading runs in slices of ``budget_s`` seconds and raises SeedInProgress until it is complete."""
    if _ready.is_set():
        return
    with _ready_lock:
        if _ready.is_set():
            return
        if settings.is_production and len(settings.SESSION_SECRET or settings.JWT_SECRET or "") < 32:
            # without it, sessions would be signed with a public default and could be forged
            raise StartupConfigError("SESSION_SECRET is not set. Add a random value of at least 32 characters "
                                     "in Vercel → Settings → Environment Variables, then redeploy.")
        if settings.on_vercel and settings.database_url.startswith("sqlite") and not settings.ALLOW_EPHEMERAL_DB:
            raise StartupConfigError("DATABASE_URL is not set. On Vercel each function has its own temporary disk, "
                                     "so Echo needs a Postgres database (Supabase or Neon): add DATABASE_URL in "
                                     "Vercel → Settings → Environment Variables, then redeploy.")
        db.get_engine()
        try:
            pipeline.close_stalled()  # uploads a stopped function left in "Processing"
        except Exception as exc:  # noqa: BLE001 — never block start-up on this clean-up
            log("ERROR", "pipeline", f"close_stalled: {type(exc).__name__}")
        try:
            restore_demo_accounts()
        except Exception as exc:  # noqa: BLE001 — e.g. tables not created yet on a brand-new database
            log("ERROR", "auth", f"restore_demo_accounts: {type(exc).__name__}")
        if settings.AUTO_SEED_DEMO:
            from .seed import SeedInProgress, seed_step

            try:
                done = seed_step(budget_s)
            except Exception as exc:  # keep the API up; the admin console shows the error
                log("ERROR", "seed", f"{type(exc).__name__}: {exc}"[:500])
                done = True
            if not done:
                raise SeedInProgress("Echo is loading its SAMPLE data for the first time.")
        _ready.set()


# Long-running servers (Docker, `make dev-api`) start loading the SAMPLE data in the background as soon
# as the process starts (run_app.py sets ECHO_BACKGROUND_SEED), instead of inside the first request.
_BACKGROUND_SEED = os.environ.get("ECHO_BACKGROUND_SEED", "").lower() in ("1", "true", "yes")
READY_WAIT_SECONDS = 20.0
_start_error: Dict[str, str] = {}
LOADING_DETAIL = "Echo is loading its SAMPLE data for the first time. This page retries by itself in a few seconds."


def _safe_message(exc: BaseException) -> str:
    if isinstance(exc, (db.SchemaMismatch, StartupConfigError)):
        return str(exc)  # names settings, tables and columns only, never credentials
    hint = db.connection_hint(exc)
    if hint:
        return f"Echo could not reach its database: {hint}."
    return f"Echo could not start ({type(exc).__name__}). Check DATABASE_URL and the server logs."


def _background_ready() -> None:
    import sys
    import time as _time
    import traceback

    from .seed import SeedInProgress

    while True:
        try:
            ensure_ready(budget_s=1e9)
            return
        except SeedInProgress:
            _time.sleep(2)  # another process holds the loading lock
        except Exception as exc:  # e.g. DATABASE_URL unreachable: say so instead of "still loading" forever
            _start_error["detail"] = type(exc).__name__
            _start_error["message"] = _safe_message(exc)
            print("Echo start-up failed (database or seed):", file=sys.stderr)  # shown in the server logs
            traceback.print_exc()
            return


@app.on_event("startup")
def _start_background_seed() -> None:
    if _BACKGROUND_SEED and not _ready.is_set():
        threading.Thread(target=_background_ready, name="echo-seed", daemon=True).start()


@app.middleware("http")
async def _init_and_headers(request: Request, call_next):
    if request.url.path.startswith("/api") and request.url.path != "/api/health":
        from starlette.concurrency import run_in_threadpool

        if _BACKGROUND_SEED:
            if _start_error and not _ready.is_set():
                return JSONResponse({"detail": _start_error["message"]}, status_code=503)
            if not await run_in_threadpool(_ready.wait, READY_WAIT_SECONDS):
                return JSONResponse({"detail": LOADING_DETAIL}, status_code=503,
                                    headers={"Retry-After": "5", "Cache-Control": "no-store"})
        else:
            from .seed import SeedInProgress

            try:
                await run_in_threadpool(ensure_ready)
            except SeedInProgress:
                return JSONResponse({"detail": LOADING_DETAIL}, status_code=503,
                                    headers={"Retry-After": "3", "Cache-Control": "no-store"})
            except Exception as exc:  # noqa: BLE001 — answer clearly instead of a bare 500
                import traceback

                traceback.print_exc()
                return JSONResponse({"detail": _safe_message(exc)}, status_code=503, headers={"Cache-Control": "no-store"})
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path.startswith("/api"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


_FIELD_NAMES = {"title": "Title", "text": "Text", "doc_date": "Document date", "visibility": "Who can read it",
                "startup": "Startup", "question": "Question", "username": "Username", "password": "Password",
                "full_name": "Full name", "draft": "Draft"}


def _readable(err: Dict[str, Any]) -> str:
    field = next((str(x) for x in reversed(err.get("loc") or []) if not isinstance(x, int)), "")
    name = _FIELD_NAMES.get(field, field.replace("_", " ").capitalize() or "Request")
    ctx, kind = err.get("ctx") or {}, err.get("type", "")
    if kind == "string_too_short":
        return f"{name} must be at least {ctx.get('min_length')} characters."
    if kind == "string_too_long":
        return f"{name} must be at most {ctx.get('max_length')} characters."
    if kind == "missing":
        return f"{name} is required."
    if kind == "string_pattern_mismatch" and field.endswith("date"):
        return f"{name} must be a date (YYYY-MM-DD)."
    return f"{name}: {err.get('msg', 'is not valid')}."


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, exc: RequestValidationError):
    """Plain sentences ("Text must be at least 20 characters.") instead of raw validator output."""
    return JSONResponse(status_code=422, content={"detail": " ".join(dict.fromkeys(_readable(e) for e in exc.errors()))})


@app.exception_handler(ValueError)
async def _value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


Anyone = Depends(current_user)
Manager = Depends(require("manager", "admin"))
Admin = Depends(require("admin"))


# ---- request bodies ------------------------------------------------------------

class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class PasswordBody(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    conversation_id: Optional[str] = None
    as_of: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    startup: Optional[str] = None
    baseline: bool = False


class TextUpload(BaseModel):
    title: str = Field(default="", max_length=300)  # blank: taken from the text's first line
    text: str = Field(min_length=20, max_length=200_000)
    startup: Optional[str] = None
    visibility: str = "shared"
    doc_date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    language: str = Field(default="", max_length=10)  # blank: detected


class VisibilityBody(BaseModel):
    visibility: str


class ChunkEdit(BaseModel):
    text: str = Field(min_length=10, max_length=20_000)
    note: str = ""


class DecideBody(BaseModel):
    decision: str
    note: str = ""


class ResolveBody(BaseModel):
    keep_id: str
    note: str = ""


class CheckBody(BaseModel):
    text: str = Field(min_length=20, max_length=5000)
    kind: str = "issue"


class FeedbackBody(BaseModel):
    value: str


class LessonBody(BaseModel):
    text: str = Field(min_length=20, max_length=2000)
    context: str = ""
    visibility: str = "programme"


class LessonFeedback(BaseModel):
    helped: bool


class ReviveBody(BaseModel):
    memory_id: str


class SettingsBody(BaseModel):
    values: Dict[str, Any]


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=200)
    role: str
    password: str = Field(min_length=8, max_length=200)
    startups: List[str] = []
    title: str = ""


class UserUpdate(BaseModel):
    role: Optional[str] = None
    active: Optional[bool] = None
    full_name: Optional[str] = None
    startups: Optional[List[str]] = None
    reset_password: Optional[str] = Field(default=None, min_length=8)


# ---- public --------------------------------------------------------------------

@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"status": "ok", "service": "echo", "version": VERSION, "ready": _ready.is_set(),
            **({"start_failed": _start_error["detail"]} if _start_error else {})}


@app.get("/api/meta")
def meta() -> Dict[str, Any]:
    demo = []
    if settings.SHOW_DEMO_LOGINS and settings.AUTO_SEED_DEMO:
        from .seed import manifest

        try:
            demo = [{"username": u["username"], "name": u["full_name"], "role": ROLE_LABELS[u["role"]],
                     "title": u.get("title", "")} for u in manifest()["users"] if u.get("demo")]
        except FileNotFoundError:
            demo = []
    return {"app": settings.APP_NAME, "org": settings.ORG_NAME, "unit": settings.ORG_UNIT, "version": VERSION,
            "database": db.backend_label(), "ephemeral": settings.is_ephemeral_store,
            "demo_logins": demo, "demo_password": settings.DEMO_PASSWORD if demo else None,
            "sample_data": settings.AUTO_SEED_DEMO,
            "llm": {"model": settings.GEMMA_MODEL_NAME, "on": bool(settings.llm_configured)},
            "lockout": f"After {MAX_FAILED} failed attempts the account is locked for 5 minutes."}


# ---- auth ----------------------------------------------------------------------

def _set_session(response: Response, token: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, max_age=settings.TOKEN_HOURS * 3600, httponly=True,
                        secure=settings.COOKIE_SECURE or settings.is_production or settings.on_vercel, samesite="lax", path="/")


@app.post("/api/auth/login")
def login(body: LoginBody, response: Response) -> Dict[str, Any]:
    u = authenticate(body.username, body.password)
    token = make_token(u)
    _set_session(response, token)
    return {"user": public_user(u), "token": token}


@app.get("/api/auth/me")
def me(user=Anyone) -> Dict[str, Any]:
    return public_user(user)


@app.post("/api/auth/logout")
def logout(response: Response, request: Request) -> Dict[str, str]:
    try:
        u = current_user(request)
        audit_event(u["username"], u["role"], "Signed out")
    except HTTPException:
        pass
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": "signed out"}


@app.post("/api/auth/password")
def change_password(body: PasswordBody, user=Anyone) -> Dict[str, str]:
    if not verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(400, "The current password is not right.")
    db.execute(db.update(db.users).where(db.users.c.id == user["id"]).values(
        password_hash=hash_password(body.new_password)))
    audit_event(user["username"], user["role"], "Password changed", user["username"])
    return {"ok": "Password changed."}


@app.get("/api/profile")
def profile(user=Anyone) -> Dict[str, Any]:
    return {"user": public_user(user),
            "signins": db.rows(db.select(db.signins).where(db.signins.c.username == user["username"])
                               .order_by(db.signins.c.id.desc()).limit(15))}


# ---- home ----------------------------------------------------------------------

@app.get("/api/dashboard")
def dashboard(user=Anyone):
    return overview.dashboard(user)


@app.get("/api/startups")
def startups(user=Anyone):
    rows = db.rows(db.select(db.startups).order_by(db.startups.c.name))
    mentors = db.rows(db.select(db.users.c.full_name, db.users.c.startups).where(db.users.c.role == "mentor"))
    for r in rows:
        r["mentors"] = [m["full_name"] for m in mentors if r["name"] in (m["startups"] or [])]
    return rows


@app.get("/api/notifications")
def notifications(user=Anyone):
    items = db.rows(db.select(db.notifications).where(db.notifications.c.username == user["username"])
                    .order_by(db.notifications.c.created_at.desc()).limit(50))
    return {"items": items, "unread": sum(1 for n in items if not n["read"])}


@app.post("/api/notifications/read")
def notifications_read(user=Anyone):
    db.execute(db.update(db.notifications).where(db.notifications.c.username == user["username"]).values(read=True))
    return {"ok": True}


# ---- library ---------------------------------------------------------------------

@app.get("/api/documents")
def documents(startup: str = "", q: str = "", stage: str = "", user=Anyone):
    scope = access.scope_of(user)
    where = []
    if startup == "__hub__":
        where.append(db.documents.c.startup.is_(None))
    elif startup:
        where.append(db.documents.c.startup == startup)
    if stage:
        where.append(db.documents.c.stage == stage)
    if q:
        where.append(db.func.lower(db.documents.c.title).contains(q.lower()))
    cols = [c for c in db.documents.c if c.name not in ("raw_text", "text")]
    docs = access.documents(scope, where=where, columns=cols)
    counts = {r["document_id"]: r["n"] for r in db.rows(
        db.select(db.chunks.c.document_id, db.func.count().label("n")).group_by(db.chunks.c.document_id))}
    units = {r["document_id"]: r["n"] for r in db.rows(
        db.select(db.memories.c.document_id, db.func.count().label("n")).group_by(db.memories.c.document_id))}
    for d in docs:
        d["chunks"], d["units"] = counts.get(d["id"], 0), units.get(d["id"], 0)
        d["can_edit"] = access.can_edit_document(scope, d)
    return {"items": docs, "visibility_choices": access.visible_upload_choices(scope),
            "upload_startups": (user.get("startups") or []) if user["role"] in ("founder",) else
            ([*(user.get("startups") or [])] if user["role"] == "mentor" else [s for s in access.startup_names(scope)]),
            "can_upload_hub": user["role"] != "founder"}


@app.post("/api/documents")
async def upload(file: UploadFile = File(...), title: str = Form(""), startup: str = Form(""),
                 visibility: str = Form("shared"), doc_date: str = Form(""), language: str = Form(""),
                 user=Anyone):
    data = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    from starlette.concurrency import run_in_threadpool

    doc = await run_in_threadpool(pipeline.ingest, user, file.filename or "upload", data, title, startup or None,
                                  visibility, doc_date or None, language=language)
    return _with_f4(user, {k: v for k, v in doc.items() if k not in ("raw_text", "text")})


def _title_from_text(text: str) -> str:
    line = next((ln.strip(" #*-\t") for ln in text.splitlines() if ln.strip(" #*-\t")), "Pasted text")
    if len(line) > 80:
        line = line[:80].rsplit(" ", 1)[0] + " …"
    return line


@app.post("/api/documents/text")
def upload_text(body: TextUpload, user=Anyone):
    title = body.title.strip()
    if len(title) < 3:
        title = _title_from_text(body.text)
    doc = pipeline.ingest(user, f"{title[:80]}.md", body.text.encode(), title, body.startup,
                          body.visibility, body.doc_date, language=body.language)
    return _with_f4(user, {k: v for k, v in doc.items() if k not in ("raw_text", "text")})


@app.get("/api/documents/{doc_id}")
def document(doc_id: str, user=Anyone):
    scope = access.scope_of(user)
    d = access.document(scope, doc_id)
    d["chunks"] = access.chunks(scope, where=[db.chunks.c.document_id == doc_id],
                                columns=[db.chunks.c.id, db.chunks.c.ord, db.chunks.c.section, db.chunks.c.page,
                                         db.chunks.c.text, db.chunks.c.edited, db.chunks.c.embed_signature])
    d["units"] = access.memories(scope, where=[db.memories.c.document_id == doc_id])
    d["run"] = tracking.get_run(d["run_id"]) if d["run_id"] else None
    d["can_edit"] = access.can_edit_document(scope, d)
    d.pop("raw_text", None)
    return d


@app.patch("/api/documents/{doc_id}")
def document_visibility(doc_id: str, body: VisibilityBody, user=Anyone):
    return {k: v for k, v in pipeline.change_visibility(user, doc_id, body.visibility).items()
            if k not in ("raw_text", "text")}


@app.delete("/api/documents/{doc_id}")
def document_delete(doc_id: str, user=Anyone):
    pipeline.delete_document(user, doc_id)
    return {"ok": True}


@app.post("/api/documents/{doc_id}/continue")
def document_continue(doc_id: str, user=Anyone):
    return {k: v for k, v in pipeline.continue_processing(user, doc_id).items() if k not in ("raw_text", "text")}


@app.post("/api/documents/{doc_id}/reprocess")
def document_reprocess(doc_id: str, user=Anyone):
    return {k: v for k, v in pipeline.reprocess(user, doc_id).items() if k not in ("raw_text", "text")}


@app.put("/api/chunks/{chunk_id}")
def chunk_edit(chunk_id: str, body: ChunkEdit, user=Anyone):
    c = pipeline.edit_chunk(user, chunk_id, body.text, body.note)
    c.pop("embedding", None)
    return c


@app.get("/api/chunks/{chunk_id}")
def chunk_get(chunk_id: str, user=Anyone):
    scope = access.scope_of(user)
    c = access.chunk(scope, chunk_id)
    c.pop("embedding", None)
    d = access.document(scope, c["document_id"])
    c["document"] = {k: d[k] for k in ("id", "title", "startup", "doc_date", "visibility", "author")}
    c["revisions"] = db.rows(db.select(db.revisions).where(db.revisions.c.chunk_id == chunk_id)
                             .order_by(db.revisions.c.at.desc()))
    return c


# ---- Ask Echo and search ----------------------------------------------------------

@app.post("/api/ask")
def ask(body: AskBody, user=Anyone):
    res = ask_mod.ask(user, body.question, body.conversation_id, body.as_of, body.startup, body.baseline)
    if not body.baseline:  # new sections are attached beside the unchanged answer
        res["extras"] = features.side_outputs(user, body.question)
        res["faq"] = hub.faq_match(access.scope_of(user), body.question)
    return res


# ---- F1–F5 (shared knowledge layer) -------------------------------------------------------------

def _with_f4(user: Dict[str, Any], doc: Dict[str, Any]) -> Dict[str, Any]:
    """Attach the F4 extraction report to an upload response (the existing fields are unchanged)."""
    if doc.get("stage") == "Ready":
        try:
            doc["f4"] = features.document_report(user, doc["id"])
        except HTTPException:
            pass
    return doc


class DraftBody(BaseModel):
    text: str = Field(max_length=8000)
    session_id: str = Field("default", max_length=64)
    paused: bool = False


class DismissBody(BaseModel):
    claim_id: str = Field(max_length=64)
    session_id: str = Field("default", max_length=64)


class AssistBody(BaseModel):
    event: str
    text: str = Field("", max_length=8000)
    doc_id: Optional[str] = None
    session_id: str = Field("default", max_length=64)
    paused: bool = False
    as_of: Optional[str] = None


@app.post("/api/radar")
def radar(body: DraftBody, user=Anyone):
    return features.radar(user, body.text, body.session_id, body.paused)


@app.post("/api/radar/dismiss")
def radar_dismiss(body: DismissBody, user=Anyone):
    return features.dismiss(user, body.session_id, body.claim_id)


@app.post("/api/assist")
def assist(body: AssistBody, user=Anyone):
    return features.assist(user, body.event, body.text, body.doc_id, body.session_id, body.paused, body.as_of)


@app.get("/api/autopsy")
def autopsy(q: str, user=Anyone):
    return features.autopsy(user, q)


@app.get("/api/busfactor")
def busfactor(q: str = "", user=Anyone):
    return features.bus_factor(user, q)


@app.get("/api/replay")
def replay(topic: str, date_from: Optional[str] = None, date_to: Optional[str] = None, as_of: Optional[str] = None,
           user=Anyone):
    return features.replay(user, topic, date_from, date_to, as_of)


@app.get("/api/layer/documents/{doc_id}/report")
def layer_report(doc_id: str, user=Anyone):
    return features.document_report(user, doc_id)


@app.get("/api/layer/claims")
def layer_claims(kind: str = "", current_only: bool = False, user=Anyone):
    scope = access.scope_of(user)
    rows = layer.claims(scope, where=[db.claims.c.kind == kind] if kind else [])
    return layer.current(rows) if current_only else rows


@app.get("/api/conversations")
def conversations(user=Anyone):
    return ask_mod.conversations(user)


@app.get("/api/conversations/{conv_id}")
def conversation(conv_id: str, user=Anyone):
    return ask_mod.conversation(user, conv_id)


@app.delete("/api/conversations/{conv_id}")
def conversation_delete(conv_id: str, user=Anyone):
    ask_mod.delete_conversation(user, conv_id)
    return {"ok": True}


@app.get("/api/search")
def search(q: str, baseline: bool = False, top_k: int = 10, user=Anyone):
    if len(q.strip()) < 2:
        raise HTTPException(400, "Type at least two characters.")
    res = retrieval.search(access.scope_of(user), q, top_k=min(max(top_k, 1), 30), baseline=baseline)
    return {"hits": [h.public() for h in res.hits], "mode": res.mode, "linked_phrases": res.linked_phrases,
            "expanded_concepts": res.expanded_concepts, "stats": res.stats, "latency_ms": res.latency_ms}


# ---- organisational memory -----------------------------------------------------------

@app.get("/api/memory/timeline")
def memory_timeline(startup: str = "", kind: str = "", as_of: str = "", user=Anyone):
    return memory.timeline(access.scope_of(user), startup or None, kind or None, as_of or None)


@app.get("/api/memory/map")
def memory_map(startup: str = "", kinds: str = "", since: str = "", until: str = "", entities: bool = True,
               q: str = "", user=Anyone):
    """Memory Map: the graph of startups, memory units and named entities the user can see (memorymap.py)."""
    return memorymap.view(access.scope_of(user), startup, [k for k in kinds.split(",") if k], since[:10], until[:10],
                          entities, q[:500])


@app.get("/api/memory/map/node")
def memory_map_node(id: str, user=Anyone):
    return memorymap.node(access.scope_of(user), id)


@app.get("/api/memory/facts")
def memory_facts(as_of: str, startup: str = "", user=Anyone):
    if not as_of.strip():
        raise HTTPException(400, "as_of must be a date (YYYY-MM-DD).")
    return memory.facts_as_of(access.scope_of(user), as_of, startup or None)


@app.get("/api/memory/contradictions")
def memory_contradictions(user=Anyone):
    return memory.contradictions(access.scope_of(user))


@app.post("/api/memory/contradictions/{edge_id}/resolve")
def memory_resolve(edge_id: str, body: ResolveBody, user=Manager):
    return memory.resolve_contradiction(access.scope_of(user), edge_id, body.keep_id, user, body.note)


@app.get("/api/memory/graph")
def memory_graph(startup: str = "", user=Anyone):
    return overview.graph(user, startup)


@app.get("/api/memory/{memory_id}/history")
def memory_history(memory_id: str, user=Anyone):
    return memory.decision_history(access.scope_of(user), memory_id)


# ---- Forgotten Knowledge Discovery ------------------------------------------------------

@app.get("/api/discoveries")
def discoveries(verdict: str = "applicable", item_id: str = "", user=Anyone):
    return discovery.for_user(user, verdict or None, item_id or None)


@app.post("/api/discoveries/{discovery_id}/feedback")
def discovery_feedback(discovery_id: str, body: FeedbackBody, user=Anyone):
    return discovery.feedback(user, discovery_id, body.value)


@app.post("/api/discover/check")
def discover_check(body: CheckBody, user=Anyone):
    return discovery.check_text(user, body.text, body.kind)


# ---- Knowledge Cemetery and lessons -------------------------------------------------------

@app.get("/api/cemetery")
def cemetery_list(q: str = "", reason: str = "", include_proposed: bool = False, user=Anyone):
    return cemetery.records(access.scope_of(user), include_proposed, q, reason)


@app.get("/api/cemetery/{rec_id}")
def cemetery_get(rec_id: str, user=Anyone):
    return cemetery.record(access.scope_of(user), rec_id)


@app.post("/api/cemetery/{rec_id}/revive")
def cemetery_revive(rec_id: str, body: ReviveBody, user=Anyone):
    return cemetery.revive(access.scope_of(user), rec_id, body.memory_id, user)


@app.get("/api/lessons")
def lessons(user=Anyone):
    return cemetery.lessons(access.scope_of(user))


@app.post("/api/lessons")
def lesson_create(body: LessonBody, user=Anyone):
    if body.visibility not in access.VISIBILITY:
        raise HTTPException(400, "Unknown visibility.")
    return cemetery.propose_lesson(user, body.text, body.context, visibility=body.visibility)


@app.post("/api/lessons/{lesson_id}/feedback")
def lesson_feedback(lesson_id: str, body: LessonFeedback, user=Anyone):
    return cemetery.lesson_feedback(access.scope_of(user), lesson_id, body.helped)


# ---- Review Inbox ---------------------------------------------------------------------

@app.get("/api/review")
def review_list(state: str = "open", kind: str = "", user=Manager):
    return review.inbox(user, state, kind or None)


@app.get("/api/review/counts")
def review_counts(user=Manager):
    return review.counts()


@app.post("/api/review/{proposal_id}/decide")
def review_decide(proposal_id: str, body: DecideBody, user=Manager):
    return review.decide(proposal_id, body.decision, body.note, user)


@app.post("/api/review/{proposal_id}/undo")
def review_undo(proposal_id: str, user=Manager):
    return review.undo(proposal_id, user)


# ---- administration ---------------------------------------------------------------------

def _csv(rows_: list, filename: str) -> Response:
    buf = io.StringIO()
    if rows_:
        w = csv.DictWriter(buf, fieldnames=list(rows_[0].keys()))
        w.writeheader()
        for r in rows_:
            w.writerow({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in r.items()})
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ---- wiki, FAQ, processing queue, chat forks, experiments (app/hub.py) ------------------------------

class NoteBody(BaseModel):
    body: str = Field(min_length=1, max_length=20_000)
    visibility: str = "programme"
    startup: Optional[str] = None
    note: str = Field("", max_length=300)
    sources: List[str] = Field(default_factory=list, max_length=20)


class RollbackBody(BaseModel):
    version: int = Field(ge=1)


class FaqBody(BaseModel):
    question: str = Field(min_length=5, max_length=500)
    answer: str = Field(min_length=2, max_length=8000)
    visibility: str = "programme"
    startup: Optional[str] = None
    sources: List[str] = Field(default_factory=list, max_length=20)
    tags: List[str] = Field(default_factory=list, max_length=10)


class ForkBody(BaseModel):
    message_id: str = Field(max_length=64)
    include: bool = True


@app.get("/api/wiki")
def wiki_index(q: str = "", user=Anyone):
    return hub.wiki_index(access.scope_of(user), q)


@app.get("/api/wiki/{entity_id}")
def wiki_page(entity_id: str, user=Anyone):
    return hub.wiki_page(access.scope_of(user), entity_id)


@app.put("/api/wiki/{entity_id}/note")
def wiki_note(entity_id: str, body: NoteBody, user=Manager):
    row = hub.wiki_save_note(user, entity_id, body.body, body.visibility, body.startup, body.note, body.sources)
    audit_event(user["username"], user["role"], "wiki.edit", f"{entity_id} v{row['version']} ({row['visibility']})")
    return row


@app.get("/api/wiki/{entity_id}/revisions")
def wiki_revisions(entity_id: str, user=Manager):
    return hub.wiki_revisions(access.scope_of(user), entity_id)


@app.post("/api/wiki/{entity_id}/rollback")
def wiki_rollback(entity_id: str, body: RollbackBody, user=Manager):
    row = hub.wiki_rollback(user, entity_id, body.version)
    audit_event(user["username"], user["role"], "wiki.rollback", f"{entity_id} to v{body.version}")
    return row


@app.get("/api/faqs")
def faq_list(q: str = "", user=Anyone):
    return hub.faqs(access.scope_of(user), q)


@app.post("/api/faqs")
def faq_create(body: FaqBody, user=Manager):
    row = hub.faq_save(user, body.question, body.answer, body.visibility, body.startup, body.sources, body.tags)
    audit_event(user["username"], user["role"], "faq.create", f"{body.question[:80]} ({row['visibility']})")
    return row


@app.put("/api/faqs/{faq_id}")
def faq_update(faq_id: str, body: FaqBody, user=Manager):
    row = hub.faq_save(user, body.question, body.answer, body.visibility, body.startup, body.sources, body.tags,
                       faq_id=faq_id)
    audit_event(user["username"], user["role"], "faq.update", f"{faq_id} ({row['visibility']})")
    return row


@app.delete("/api/faqs/{faq_id}")
def faq_remove(faq_id: str, user=Manager):
    hub.faq_delete(access.scope_of(user), faq_id)
    audit_event(user["username"], user["role"], "faq.delete", faq_id)
    return {"ok": True}


@app.get("/api/tasks")
def task_queue(user=Manager):
    return hub.task_queue(access.scope_of(user))


@app.get("/api/documents/{doc_id}/timeline")
def document_timeline(doc_id: str, user=Anyone):
    return hub.document_timeline(access.scope_of(user), doc_id)


@app.post("/api/conversations/{conv_id}/fork")
def conversation_fork(conv_id: str, body: ForkBody, user=Anyone):
    return hub.fork_conversation(user, conv_id, body.message_id, body.include)


@app.get("/api/conversations/{conv_id}/lineage")
def conversation_lineage(conv_id: str, user=Anyone):
    ask_mod.conversation(user, conv_id)
    return hub.lineage(user, conv_id)


@app.get("/api/admin/experiments")
def admin_experiments(user=Admin):
    return hub.experiments()


@app.get("/api/admin/experiments/{name}/series")
def admin_experiment_series(name: str, metric: str, user=Admin):
    return hub.metric_series(name, metric)


@app.get("/api/admin/compare")
def admin_compare(ids: str, user=Admin):
    return hub.compare_runs(ids.split(","))


@app.post("/api/admin/mlflow/test")
def admin_mlflow_test(user=Admin):
    return {**hub.mirror_status(), **tracking.check_mlflow()}


@app.get("/api/rules")
def rules_policy(user=Anyone):
    from . import rules

    return rules.policy()


@app.get("/api/admin/engines")
def admin_engines(user=Admin):
    return overview.engines()


@app.get("/api/admin/runs")
def admin_runs(experiment: Optional[str] = None, limit: int = 100, user=Admin):
    return {"runs": tracking.list_runs(experiment, min(limit, 500)), "experiments": tracking.experiment_summary(),
            "mlflow": tracking.check_mlflow()}


@app.get("/api/admin/runs/{run_id}")
def admin_run(run_id: str, user=Admin):
    r = tracking.get_run(run_id)
    if not r:
        raise HTTPException(404, "No such run.")
    return r


@app.post("/api/admin/evaluate")
def admin_evaluate(user=Admin):
    from . import evaluate

    return evaluate.run(user["username"])


@app.get("/api/admin/evaluations")
def admin_evaluations(user=Admin):
    return tracking.list_runs("evaluation", 20)


@app.get("/api/admin/settings")
def admin_settings(user=Admin):
    return {"values": governance.get_settings_values(), "defaults": governance.DEFAULT_SETTINGS,
            "help": governance.SETTING_HELP}


@app.put("/api/admin/settings")
def admin_settings_save(body: SettingsBody, user=Admin):
    out = {"values": governance.update_settings(body.values, user)}
    retrieval.invalidate()
    return out


@app.get("/api/admin/syslog")
def admin_syslog(level: Optional[str] = None, user=Admin):
    return governance.recent_syslog(300, level)


@app.get("/api/admin/audit")
def admin_audit(username: str = "", action: str = "", user=Admin):
    stmt = db.select(db.audit).order_by(db.audit.c.seq.desc())
    if username:
        stmt = stmt.where(db.audit.c.username == username)
    if action:
        stmt = stmt.where(db.audit.c.action == action)
    return {"entries": db.rows(stmt.limit(500)), "chain": governance.verify_chain(),
            "users": sorted({r["username"] for r in db.rows(db.select(db.audit.c.username))}),
            "actions": sorted({r["action"] for r in db.rows(db.select(db.audit.c.action))})}


@app.get("/api/admin/audit/export")
def admin_audit_export(user=Admin) -> Response:
    return _csv(db.rows(db.select(db.audit).order_by(db.audit.c.seq)), "echo-audit-log.csv")


def demo_usernames() -> set:
    """Accounts the sign-in page lists with the public demo password. While they are listed they stay usable:
    nobody can disable, demote, move or re-password them (anyone can sign in as the demo admin)."""
    if not (settings.SHOW_DEMO_LOGINS and settings.AUTO_SEED_DEMO):
        return set()
    from .seed import manifest

    try:
        return {u["username"] for u in manifest()["users"] if u.get("demo")}
    except FileNotFoundError:
        return set()


def restore_demo_accounts() -> int:
    """Re-enable listed demo accounts that were disabled. Passwords and roles are not touched."""
    names = demo_usernames()
    if not names:
        return 0
    off = db.rows(db.select(db.users.c.username).where(db.users.c.username.in_(sorted(names)),
                                                        db.users.c.active.is_(False)))
    for u in off:
        db.execute(db.update(db.users).where(db.users.c.username == u["username"]).values(active=True))
        audit_event("system", "admin", "Account enabled", u["username"], "disabled", "demo account listed on the sign-in page")
    return len(off)


@app.get("/api/access/map")
def access_map(user=Anyone):
    """Which role opens which page and may do which action (the same map the tests check the API against)."""
    from . import rolemap

    return {**rolemap.role_map(), "mine": rolemap.pages_for(user["role"])}


@app.get("/api/admin/users")
def admin_users(user=Admin):
    demo = demo_usernames()
    return {"users": [{**public_user(u), "demo": u["username"] in demo}
                      for u in db.rows(db.select(db.users).order_by(db.users.c.created_at))],
            "signins": db.rows(db.select(db.signins).order_by(db.signins.c.id.desc()).limit(50)),
            "roles": ROLE_LABELS}


def _check_role_startups(role: str, startups_: List[str]) -> None:
    if role not in ROLE_LABELS:
        raise HTTPException(400, "Unknown role.")
    known = {r["name"] for r in db.rows(db.select(db.startups.c.name))}
    if set(startups_) - known:
        raise HTTPException(400, f"Unknown startup: {', '.join(sorted(set(startups_) - known))}")
    if role == "founder" and len(startups_) != 1:
        raise HTTPException(400, "A founder belongs to exactly one startup.")


@app.post("/api/admin/users")
def admin_user_create(body: UserCreate, user=Admin):
    if db.one(db.select(db.users).where(db.func.lower(db.users.c.username) == body.username.lower())):
        raise HTTPException(409, "That username is taken.")
    _check_role_startups(body.role, body.startups)
    u = {"id": db.new_id(), "username": body.username.lower(), "full_name": body.full_name, "email": "",
         "role": body.role, "startups": body.startups, "title": body.title,
         "password_hash": hash_password(body.password), "active": True, "failed_attempts": 0,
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
    if u["username"] in demo_usernames() and (
            body.active is False or body.reset_password or (body.role and body.role != u["role"])
            or (body.startups is not None and body.startups != (u["startups"] or []))):
        raise HTTPException(409, "This is a demo account listed on the sign-in page. It cannot be disabled, "
                                 "given a new password, or moved to another role or startup while demo logins are shown.")
    values: Dict[str, Any] = {}
    role = body.role or u["role"]
    startups_ = body.startups if body.startups is not None else (u["startups"] or [])
    if body.role or body.startups is not None:
        _check_role_startups(role, startups_)
    if body.role and body.role != u["role"]:
        values["role"] = body.role
        audit_event(user["username"], user["role"], "Role changed", u["username"], u["role"], body.role)
    if body.startups is not None and body.startups != (u["startups"] or []):
        values["startups"] = body.startups
        audit_event(user["username"], user["role"], "Startups changed", u["username"],
                    ", ".join(u["startups"] or []), ", ".join(body.startups))
    if body.active is not None and body.active != u["active"]:
        values["active"] = body.active
        audit_event(user["username"], user["role"], "Account " + ("enabled" if body.active else "disabled"),
                    u["username"])
    if body.full_name:
        values["full_name"] = body.full_name
    if body.reset_password:
        values.update(password_hash=hash_password(body.reset_password), failed_attempts=0, locked_until=None)
        audit_event(user["username"], user["role"], "Password reset", u["username"])
    if values:
        db.execute(db.update(db.users).where(db.users.c.id == uid).values(**values))
        retrieval.invalidate()
    return public_user(db.one(db.select(db.users).where(db.users.c.id == uid)))


@app.get("/api/admin/data")
def admin_data(user=Admin):
    return overview.data_overview()


@app.post("/api/admin/data/reembed")
def admin_reembed(user=Admin):
    out = pipeline.reembed_all(user["username"])
    audit_event(user["username"], user["role"], "Chunks re-embedded", "", "", str(out["chunks"]))
    return out


@app.post("/api/admin/data/reseed")
def admin_reseed(user=Admin):
    from .seed import seed

    db.wipe_all()
    retrieval.invalidate()
    from . import governance as _gov

    _gov._settings_cache.clear()
    out = seed()
    audit_event(user["username"], user["role"], "Sample data reloaded", "", "", json.dumps(out))
    return out


@app.get("/api/admin/data/export")
def admin_export(user=Admin) -> Response:
    payload = {t.name: db.rows(db.select(t)) for t in db.ALL_TABLES if t.name not in {"users", "signins", "llm_calls"}}
    for c in payload["chunks"]:
        c.pop("embedding", None)
    audit_event(user["username"], user["role"], "Data exported")
    return Response(json.dumps(payload, ensure_ascii=False, indent=1, default=str), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="echo-export.json"'})


# ---- optional: serve the built front end (Docker / local; on Vercel the CDN serves it) --------------

STATIC_DIR = Path(os.environ.get("ECHO_STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist"))

if (STATIC_DIR / "index.html").exists():
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        target = (STATIC_DIR / path).resolve()
        if path and target.is_file() and STATIC_DIR.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(STATIC_DIR / "index.html")
