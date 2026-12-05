"""Persistence: one SQLAlchemy schema that runs on SQLite (local, Vercel /tmp) or Postgres.

Timestamps are stored as UTC ISO-8601 strings (``2026-01-31T09:15:00+00:00``) so they sort
the same on every backend; JSON columns hold lists and dicts (embeddings included).
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Float,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine

from .config import get_settings

metadata = MetaData()

users = Table(
    "users", metadata,
    Column("id", String(36), primary_key=True),
    Column("username", String(64), unique=True, nullable=False),
    Column("full_name", String(200), nullable=False),
    Column("email", String(200), default=""),
    Column("role", String(20), nullable=False),  # admin | analyst | learner
    Column("password_hash", String(200), nullable=False),
    Column("active", Boolean, default=True),
    Column("failed_attempts", Integer, default=0),
    Column("locked_until", String(40), nullable=True),
    Column("created_at", String(40), nullable=False),
    Column("last_login", String(40), nullable=True),
    Column("prefs", JSON, default=dict),
)

signins = Table(
    "signins", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(64), nullable=False),
    Column("at", String(40), nullable=False),
    Column("success", Boolean, nullable=False),
    Column("workspace", String(20), default=""),
    Column("detail", String(200), default=""),
)

documents = Table(
    "documents", metadata,
    Column("id", String(36), primary_key=True),
    Column("title", String(400), nullable=False),
    Column("source_type", String(20), nullable=False),
    Column("filename", String(400), default=""),
    Column("project_name", String(200), nullable=False),  # = Space
    Column("team_name", String(200), nullable=False),      # = mentor pod / track
    Column("author", String(200), default="Unknown"),
    Column("original_language", String(20), default="en"),
    Column("raw_text", Text, nullable=False),
    Column("translated_text", Text, nullable=False),
    Column("doc_date", String(40), nullable=False),
    Column("created_at", String(40), nullable=False),
    Column("uploaded_by", String(64), default="system"),
    Column("run_id", String(36), nullable=True),
    Column("stage", String(30), default="Completed"),
    Column("entities", JSON, default=list),
)

memories = Table(
    "memories", metadata,
    Column("id", String(36), primary_key=True),
    Column("document_id", String(36), nullable=False),
    Column("memory_type", String(30), nullable=False),
    Column("summary", Text, nullable=False),
    Column("rationale_or_constraint", Text, nullable=False),
    Column("status", String(30), default="ACTIVE"),
    Column("project_name", String(200), nullable=False),
    Column("team_name", String(200), nullable=False),
    Column("memory_date", String(40), nullable=False),
    Column("confidence_score", Float, nullable=False),
    Column("verified", Boolean, default=False),
    Column("embedding", JSON, nullable=True),
    Column("embed_signature", String(120), default=""),
    Column("phrases", JSON, default=list),  # HippoRAG phrase nodes this memory mentions
    Column("created_at", String(40), nullable=False),
)

edges = Table(
    "edges", metadata,
    Column("id", String(36), primary_key=True),
    Column("source_memory_id", String(36), nullable=False),
    Column("target_memory_id", String(36), nullable=False),
    Column("relation_type", String(40), nullable=False),
    Column("reasoning", Text, nullable=False),
    Column("created_at", String(40), nullable=False),
    Column("confirmed_by", String(64), default=""),
    Column("proposal_id", String(36), nullable=True),
)

# Review queue: nothing the engine proposes changes the memory graph until a person decides.
proposals = Table(
    "proposals", metadata,
    Column("id", String(36), primary_key=True),
    Column("ref", String(20), nullable=False),
    Column("kind", String(20), nullable=False),  # evolution | memory
    Column("trigger", String(30), nullable=False),  # supersede | invalidate | solves | thin_evidence
    Column("source_memory_id", String(36), nullable=False),
    Column("target_memory_id", String(36), nullable=True),
    Column("relation_type", String(40), nullable=True),
    Column("target_new_status", String(30), nullable=True),
    Column("reasoning", Text, default=""),
    Column("score", Float, default=0.0),
    Column("engine", String(30), default="heuristic"),
    Column("state", String(20), default="open"),  # open | need_info | confirmed | rejected
    Column("created_at", String(40), nullable=False),
    Column("run_id", String(36), nullable=True),
)

decisions = Table(
    "decisions", metadata,
    Column("id", String(36), primary_key=True),
    Column("proposal_id", String(36), nullable=False),
    Column("decision", String(20), nullable=False),  # confirm | reject | need_info
    Column("note", Text, default=""),
    Column("decided_by", String(64), nullable=False),
    Column("decided_at", String(40), nullable=False),
    Column("engine_said", String(60), default=""),
    Column("overturned", Boolean, default=False),
    Column("standing", Boolean, default=True),
)

runs = Table(
    "runs", metadata,
    Column("id", String(36), primary_key=True),
    Column("experiment", String(60), nullable=False),  # ingestion | retrieval | evaluation | maintenance
    Column("name", String(300), nullable=False),
    Column("status", String(20), nullable=False),  # RUNNING | FINISHED | FAILED
    Column("started_at", String(40), nullable=False),
    Column("ended_at", String(40), nullable=True),
    Column("duration_ms", Integer, default=0),
    Column("user", String(64), default="system"),
    Column("params", JSON, default=dict),
    Column("metrics", JSON, default=dict),
    Column("tags", JSON, default=dict),
    Column("steps", JSON, default=list),
    Column("mlflow_run_id", String(64), default=""),
    Column("mlflow_status", String(200), default=""),
)

audit = Table(
    "audit", metadata,
    Column("seq", Integer, primary_key=True),
    Column("at", String(40), nullable=False),
    Column("username", String(64), nullable=False),
    Column("role", String(20), nullable=False),
    Column("action", String(80), nullable=False),
    Column("object", String(300), default=""),
    Column("prev_value", Text, default=""),
    Column("new_value", Text, default=""),
    Column("result", String(20), default="Success"),
    Column("prev_hash", String(64), nullable=False),
    Column("hash", String(64), nullable=False),
)

syslog = Table(
    "syslog", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("at", String(40), nullable=False),
    Column("level", String(10), nullable=False),
    Column("source", String(40), nullable=False),
    Column("message", Text, nullable=False),
)

app_settings = Table(
    "app_settings", metadata,
    Column("key", String(80), primary_key=True),
    Column("value", JSON, nullable=False),
)

courses = Table(
    "courses", metadata,
    Column("id", String(36), primary_key=True),
    Column("title", String(300), nullable=False),
    Column("description", Text, default=""),
    Column("space", String(200), nullable=True),
    Column("lessons", JSON, default=list),  # [{id, title, memory_ids, document_id}]
    Column("created_by", String(64), default="system"),
    Column("created_at", String(40), nullable=False),
)

progress = Table(
    "progress", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(64), nullable=False),
    Column("course_id", String(36), nullable=False),
    Column("lesson_id", String(60), nullable=False),
    Column("completed_at", String(40), nullable=False),
    Column("correct", Boolean, nullable=True),
)

ALL_TABLES = [users, signins, documents, memories, edges, proposals, decisions, runs,
              audit, syslog, app_settings, courses, progress]

_engine: Optional[Engine] = None
_lock = threading.Lock()


def get_engine() -> Engine:
    global _engine
    with _lock:
        if _engine is None:
            url = get_settings().database_url
            kwargs: Dict[str, Any] = {"future": True, "pool_pre_ping": True}
            if url.startswith("sqlite"):
                kwargs["connect_args"] = {"check_same_thread": False}
            _engine = create_engine(url, **kwargs)
            metadata.create_all(_engine)
        return _engine


def reset_engine_for_tests(url: str) -> Engine:
    global _engine
    with _lock:
        _engine = create_engine(url, future=True, connect_args={"check_same_thread": False})
        metadata.create_all(_engine)
        return _engine


def backend_label() -> str:
    url = get_settings().database_url
    if url.startswith("sqlite"):
        return "SQLite · " + url.split("///", 1)[-1]
    if "supabase" in url:
        return "PostgreSQL · Supabase"
    if "neon" in url:
        return "PostgreSQL · Neon"
    return "PostgreSQL"


# ---- small helpers --------------------------------------------------------

def new_id() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: Optional[datetime] = None) -> str:
    dt = dt or utc_now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def rows(stmt) -> List[Dict[str, Any]]:
    with get_engine().connect() as conn:
        return [dict(r._mapping) for r in conn.execute(stmt)]


def one(stmt) -> Optional[Dict[str, Any]]:
    with get_engine().connect() as conn:
        r = conn.execute(stmt).first()
        return dict(r._mapping) if r else None


def scalar(stmt) -> Any:
    with get_engine().connect() as conn:
        return conn.execute(stmt).scalar()


def execute(stmt) -> None:
    with get_engine().begin() as conn:
        conn.execute(stmt)


def insert_row(table: Table, values: Dict[str, Any]) -> Dict[str, Any]:
    execute(insert(table).values(**values))
    return values


def insert_many(table: Table, values: Iterable[Dict[str, Any]]) -> None:
    vals = list(values)
    if vals:
        with get_engine().begin() as conn:
            conn.execute(insert(table), vals)


def count(table: Table, *where) -> int:
    stmt = select(func.count()).select_from(table)
    for w in where:
        stmt = stmt.where(w)
    return int(scalar(stmt) or 0)


def wipe_all() -> None:
    with get_engine().begin() as conn:
        for t in reversed(ALL_TABLES):
            conn.execute(delete(t))


__all__ = [
    "users", "signins", "documents", "memories", "edges", "proposals", "decisions", "runs",
    "audit", "syslog", "app_settings", "courses", "progress",
    "get_engine", "new_id", "utc_now", "iso", "parse_iso", "rows", "one", "scalar", "execute",
    "insert_row", "insert_many", "count", "wipe_all", "select", "update", "delete", "insert",
    "backend_label", "func",
]
