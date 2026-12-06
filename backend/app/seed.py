"""Load the SAMPLE dataset (data/sample/manifest.json) through the real pipeline.

Nothing is inserted by hand: users and startups come from the manifest, every document is
uploaded through :func:`pipeline.ingest` in date order, and the human decisions in
``seed_actions`` (confirm a supersede, publish cemetery records, propose and approve a lesson) are
replayed through the same services the Review Inbox uses. Demo documents (``demo/``) are left out
so they can be uploaded live; ``include_demo=True`` loads them too (used by the evaluation).
"""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from sqlalchemy import text as sa_text

from . import cemetery, db, review
from .config import get_settings
from .governance import audit_event, log
from .pipeline import ingest, process
from .security import hash_password
from .tracking import tracked

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIRS = [ROOT / "data" / "sample", Path(__file__).resolve().parents[1] / "sample"]


def sample_dir() -> Path:
    for d in SAMPLE_DIRS:
        if (d / "manifest.json").exists():
            return d
    raise FileNotFoundError("data/sample/manifest.json not found")


def manifest() -> Dict[str, Any]:
    return json.loads((sample_dir() / "manifest.json").read_text())


def ensure_users_and_startups(m: Optional[Dict[str, Any]] = None) -> None:
    m = m or manifest()
    s = get_settings()
    for st in m["startups"]:
        if not db.one(db.select(db.startups.c.id).where(db.startups.c.name == st["name"])):
            db.insert_row(db.startups, {"id": db.new_id(), "name": st["name"], "cohort": st["cohort"],
                                        "sector": st.get("sector", ""), "summary": st.get("summary", ""),
                                        "status": st.get("status", "active"), "contact": st.get("contact", "")})
    for u in m["users"]:
        if not db.one(db.select(db.users.c.id).where(db.users.c.username == u["username"])):
            db.insert_row(db.users, {"id": db.new_id(), "username": u["username"], "full_name": u["full_name"],
                                     "email": f"{u['username']}@hub.example", "role": u["role"],
                                     "startups": u.get("startups", []), "title": u.get("title", ""),
                                     "password_hash": hash_password(s.DEMO_PASSWORD), "active": True,
                                     "failed_attempts": 0, "created_at": db.iso(), "prefs": {}})


def _user(username: str) -> Dict[str, Any]:
    u = db.one(db.select(db.users).where(db.users.c.username == username))
    if not u:
        raise KeyError(username)
    return u


def _doc_id(file: str) -> Optional[str]:
    d = db.one(db.select(db.documents.c.id).where(db.documents.c.filename == Path(file).name))
    return d["id"] if d else None


def _unfinished_doc_id(file: str) -> Optional[str]:
    """A SAMPLE document whose processing was cut off (e.g. the function was stopped mid-ingest)."""
    d = db.one(db.select(db.documents.c.id, db.documents.c.stage)
               .where(db.documents.c.filename == Path(file).name))
    return d["id"] if d and d["stage"] in ("Queued", "Processing") else None


def _sample_docs(include_demo: bool = False) -> list:
    m = manifest()
    docs = [d for d in m["documents"] if include_demo or not d.get("demo_live")]
    docs.sort(key=lambda d: (bool(d.get("demo_live")), d.get("date") or ""))
    return docs


def load_documents(include_demo: bool = False, run_discovery: bool = True,
                   deadline: Optional[float] = None) -> int:
    """Ingest the SAMPLE documents not loaded yet. With ``deadline`` (time.monotonic()), stop before
    starting a document once it has passed; a later call continues with the rest."""
    base = sample_dir()
    docs = _sample_docs(include_demo)
    n = 0
    for d in docs:
        existing = _doc_id(d["file"])
        stuck = _unfinished_doc_id(d["file"]) if existing else None
        if existing and not stuck:
            continue
        if deadline is not None and n and time.monotonic() > deadline:  # at least one per slice
            break
        path = base / d["file"]
        if stuck:  # finish a document a stopped function left half-processed
            from .pipeline import has_saved_work

            if has_saved_work(stuck):
                process(stuck, None, "system", run_discovery=run_discovery, resume=True)
            else:
                process(stuck, path.read_bytes(), "system", run_discovery=run_discovery)
            n += 1
            continue
        ingest(_user(d["owner"]), path.name, path.read_bytes(), title=d["title"], startup=d.get("startup"),
               visibility=d["visibility"], doc_date=d.get("date"), author=d.get("author", ""), sample=True,
               run_discovery=run_discovery)
        n += 1
    return n


def replay_actions() -> int:
    m = manifest()
    done = 0
    for a in m["seed_actions"]:
        who = _user(a["as"])
        if a["action"] == "confirm_proposal":
            src, tgt = _doc_id(a["source_file"]), _doc_id(a["target_file"])
            src_mems = [r["id"] for r in db.rows(db.select(db.memories.c.id).where(db.memories.c.document_id == src))]
            tgt_mems = [r["id"] for r in db.rows(db.select(db.memories.c.id).where(db.memories.c.document_id == tgt))]
            props = db.rows(db.select(db.proposals).where(db.and_(
                db.proposals.c.kind == a["kind"], db.proposals.c.state == "open",
                db.proposals.c.source_id.in_(src_mems), db.proposals.c.target_id.in_(tgt_mems))))
            for p in props:
                review.decide(p["id"], "confirm", a.get("note", ""), who)
                done += 1
            if not props:
                log("WARN", "seed", f"no open {a['kind']} proposal between {a['source_file']} and {a['target_file']}")
        elif a["action"] == "publish_cemetery":
            src = _doc_id(a["source_file"])
            rec = next((r for r in db.rows(db.select(db.cemetery))
                        if any(x.get("document_id") == src for x in r["sources"] or [])), None)
            p = rec and db.one(db.select(db.proposals).where(db.and_(db.proposals.c.kind == "cemetery",
                                                                    db.proposals.c.target_id == rec["id"],
                                                                    db.proposals.c.state == "open")))
            if p:
                review.decide(p["id"], "confirm", a.get("note", ""), who)
                done += 1
            else:
                log("WARN", "seed", f"no cemetery proposal for {a['source_file']}")
        elif a["action"] == "propose_lesson":
            cemetery.propose_lesson(who, a["text"], a.get("context", ""))
            done += 1
        elif a["action"] == "approve_lesson":
            les = db.one(db.select(db.lessons).where(db.lessons.c.text.like(f"{a['match']}%")))
            p = les and db.one(db.select(db.proposals).where(db.and_(db.proposals.c.kind == "lesson",
                                                                    db.proposals.c.target_id == les["id"],
                                                                    db.proposals.c.state == "open")))
            if p:
                review.decide(p["id"], "confirm", "Approved for the hub.", who)
                done += 1
    return done


def seed(include_demo: bool = False, run_discovery: bool = True) -> Dict[str, int]:
    m = manifest()
    with tracked("maintenance", "Seed SAMPLE dataset", "system", params={"include_demo": include_demo}) as run:
        ensure_users_and_startups(m)
        n = load_documents(include_demo, run_discovery)
        acts = replay_actions() if n else 0
        run.log_metrics({"documents": n, "actions": acts})
    audit_event("system", "admin", "seed.sample", f"{n} documents, {acts} actions")
    return {"documents": n, "actions": acts}


# ---- first-start loading that survives short-lived servers (Vercel functions) ----------------------
#
# A Vercel function may be stopped after 60 s, and several may start at once. Loading therefore runs
# in slices (a time budget per request), resumes where it stopped, is guarded by a database lock so
# only one process loads at a time, and records "complete" so it never runs twice.

SEED_STATE_KEY = "_sample_seed_state"  # stored in app_settings; ignored by the settings page
_SEED_LOCK_ID = 724519031
_local_seed_lock = threading.Lock()


class SeedInProgress(RuntimeError):
    """The SAMPLE data is still loading (in this request's slice or in another process)."""


def _seed_state() -> Optional[str]:
    r = db.one(db.select(db.app_settings).where(db.app_settings.c.key == SEED_STATE_KEY))
    return r["value"] if r else None


def _set_seed_state(value: str) -> None:
    if db.one(db.select(db.app_settings).where(db.app_settings.c.key == SEED_STATE_KEY)):
        db.execute(db.update(db.app_settings).where(db.app_settings.c.key == SEED_STATE_KEY).values(value=value))
    else:
        db.insert_row(db.app_settings, {"key": SEED_STATE_KEY, "value": value})


@contextmanager
def _seed_lock() -> Iterator[bool]:
    """True if this process may load now. Postgres: a session advisory lock shared by every
    process; SQLite (one process): a thread lock."""
    eng = db.get_engine()
    if eng.dialect.name != "postgresql":
        got = _local_seed_lock.acquire(blocking=False)
        try:
            yield got
        finally:
            if got:
                _local_seed_lock.release()
        return
    with eng.connect() as conn:
        got = bool(conn.execute(sa_text("select pg_try_advisory_lock(:k)"), {"k": _SEED_LOCK_ID}).scalar())
        try:
            yield got
        finally:
            if got:
                conn.execute(sa_text("select pg_advisory_unlock(:k)"), {"k": _SEED_LOCK_ID})
            conn.commit()


def seed_step(budget_s: float = 40.0) -> bool:
    """Load the next slice of the SAMPLE data. True once everything is loaded."""
    state = _seed_state()
    if state == "complete":
        return True
    if state is None and db.count(db.documents) > 0:
        _set_seed_state("complete")  # data from before this marker existed: never load again
        return True
    with _seed_lock() as got:
        if not got:
            return False  # another process is loading
        state = _seed_state()
        if state == "complete":
            return True
        if state is None:
            _set_seed_state("loading")
        m = manifest()
        ensure_users_and_startups(m)
        load_documents(deadline=time.monotonic() + budget_s)
        if any(not _doc_id(d["file"]) or _unfinished_doc_id(d["file"]) for d in _sample_docs()):
            return False
        acts = replay_actions()
        _set_seed_state("complete")
        audit_event("system", "admin", "seed.sample", f"{len(_sample_docs())} documents, {acts} actions")
        return True


def seed_if_empty() -> Optional[Dict[str, int]]:
    if db.count(db.users) == 0:
        ensure_users_and_startups()
    if db.count(db.documents) == 0:
        return seed()
    return None
