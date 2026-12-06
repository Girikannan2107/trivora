"""Persistence: one SQLAlchemy schema that runs on SQLite (local, serverless /tmp) or Postgres.

Timestamps are stored as UTC ISO-8601 strings (``2026-01-31T09:15:00+00:00``) so they sort
the same on every backend; JSON columns hold lists and dicts (embeddings included).
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional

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
    and_,
    create_engine,
    or_,
    literal,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine

from .config import get_settings

metadata = MetaData()

# ---- people and organisation ------------------------------------------------

users = Table(
    "users", metadata,
    Column("id", String(36), primary_key=True),
    Column("username", String(64), unique=True, nullable=False),
    Column("full_name", String(200), nullable=False),
    Column("email", String(200), default=""),
    Column("role", String(20), nullable=False),  # admin | manager | mentor | founder
    Column("startups", JSON, default=list),      # founder: own startup; mentor: assigned startups
    Column("title", String(200), default=""),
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
    Column("detail", String(200), default=""),
)

startups = Table(
    "startups", metadata,
    Column("id", String(36), primary_key=True),
    Column("name", String(120), unique=True, nullable=False),
    Column("cohort", String(60), nullable=False),
    Column("sector", String(120), default=""),
    Column("summary", Text, default=""),
    Column("status", String(30), default="active"),  # active | graduated | paused | closed
    Column("contact", String(200), default=""),
)

# ---- documents, chunks and knowledge units ------------------------------------
# visibility: private (owner + manager) | shared (owner's startup, its mentors, manager) | programme

documents = Table(
    "documents", metadata,
    Column("id", String(36), primary_key=True),
    Column("title", String(400), nullable=False),
    Column("filename", String(400), default=""),
    Column("file_hash", String(64), index=True),
    Column("source_type", String(20), nullable=False),  # pdf | docx | pptx | md | txt | transcript | email | text
    Column("template", String(20), default="general"),  # general | meeting | email | report | table | presentation
    Column("startup", String(120), nullable=True, index=True),  # NULL = hub-wide
    Column("cohort", String(60), default=""),
    Column("author", String(200), default="unknown"),
    Column("owner", String(64), nullable=False),
    Column("visibility", String(20), nullable=False, default="shared"),
    Column("original_language", String(20), default="en"),
    Column("raw_text", Text, nullable=False),
    Column("text", Text, nullable=False),  # English text used for retrieval
    Column("doc_date", String(40), nullable=True),  # NULL = date unknown
    Column("created_at", String(40), nullable=False),
    Column("stage", String(30), default="Queued"),  # Queued | Processing | Ready | Failed
    Column("error", Text, default=""),
    Column("run_id", String(36), nullable=True),
    Column("sample", Boolean, default=False),
)

chunks = Table(
    "chunks", metadata,
    Column("id", String(36), primary_key=True),
    Column("document_id", String(36), nullable=False, index=True),
    Column("ord", Integer, nullable=False),
    Column("section", String(300), default=""),
    Column("page", Integer, nullable=True),
    Column("text", Text, nullable=False),
    Column("embedding", JSON, nullable=True),
    Column("embed_signature", String(120), default=""),
    Column("phrases", JSON, default=list),
    Column("edited", Boolean, default=False),
)

ingest_work = Table(  # a large upload's chunks while it is processed over several requests (see pipeline)
    "ingest_work", metadata,
    Column("id", String(36), primary_key=True),          # becomes the chunk's id
    Column("document_id", String(36), nullable=False, index=True),
    Column("ord", Integer, nullable=False),
    Column("section", String(300), default=""),
    Column("page", Integer, nullable=True),
    Column("text", Text, nullable=False),
    Column("units", JSON, nullable=True),                 # None until the chunk has been read for units
    Column("engine", String(20), default=""),
    Column("embedding", JSON, nullable=True),             # None until the chunk has its vector
    Column("embed_signature", String(120), default=""),
)

memories = Table(  # knowledge units: decisions, issues, solutions, lessons, stops, changes, facts, events
    "memories", metadata,
    Column("id", String(36), primary_key=True),
    Column("document_id", String(36), nullable=False, index=True),
    Column("chunk_id", String(36), nullable=True),
    Column("kind", String(20), nullable=False),
    Column("statement", Text, nullable=False),
    Column("why", Text, default=""),  # rationale / root cause / reason; "" = not stated
    Column("who", String(300), default="unknown"),
    Column("alternatives", Text, default=""),
    Column("status", String(20), default="active"),  # active | superseded | contested | revoked
    Column("startup", String(120), nullable=True, index=True),
    Column("valid_from", String(40), nullable=True),  # NULL = unknown
    Column("invalid_at", String(40), nullable=True),
    Column("recorded_at", String(40), nullable=False),
    Column("confidence", Float, default=0.7),
    Column("concepts", JSON, default=list),
    Column("technologies", JSON, default=list),
    Column("verified", Boolean, default=False),
)

edges = Table(
    "edges", metadata,
    Column("id", String(36), primary_key=True),
    Column("source_id", String(36), nullable=False, index=True),  # memory id
    Column("target_id", String(36), nullable=False, index=True),  # memory id (or cemetery id for revived_as)
    Column("relation", String(30), nullable=False),  # supersedes | contradicts | similar_to | lesson_from | revived_as | solves
    Column("reasoning", Text, default=""),
    Column("created_by", String(64), default="engine"),
    Column("created_at", String(40), nullable=False),
    Column("proposal_id", String(36), nullable=True),
)

# ---- review inbox ---------------------------------------------------------------

proposals = Table(
    "proposals", metadata,
    Column("id", String(36), primary_key=True),
    Column("ref", String(20), nullable=False),
    Column("kind", String(20), nullable=False),  # supersede | contradiction | cemetery | lesson | verify
    Column("source_id", String(36), nullable=True),
    Column("target_id", String(36), nullable=True),
    Column("payload", JSON, default=dict),
    Column("reasoning", Text, default=""),
    Column("score", Float, default=0.0),
    Column("engine", String(30), default="heuristic"),
    Column("state", String(20), default="open"),  # open | need_info | confirmed | rejected | closed
    Column("created_at", String(40), nullable=False),
    Column("run_id", String(36), nullable=True),
)

decisions = Table(
    "decisions", metadata,
    Column("id", String(36), primary_key=True),
    Column("proposal_id", String(36), nullable=False, index=True),
    Column("decision", String(20), nullable=False),  # confirm | reject | need_info
    Column("note", Text, default=""),
    Column("decided_by", String(64), nullable=False),
    Column("decided_at", String(40), nullable=False),
    Column("standing", Boolean, default=True),
)

# ---- Knowledge Cemetery and lessons --------------------------------------------

cemetery = Table(
    "cemetery", metadata,
    Column("id", String(36), primary_key=True),
    Column("ref", String(20), nullable=False),
    Column("idea", String(400), nullable=False),
    Column("startup", String(120), nullable=True, index=True),
    Column("cohort", String(60), default=""),
    Column("started", String(40), nullable=True),
    Column("stopped", String(40), nullable=True),
    Column("status", String(20), default="discontinued"),  # failed | abandoned | paused | discontinued | rejected
    Column("goal", Text, default="unknown"),
    Column("tried", Text, default="unknown"),
    Column("why_stopped", Text, default="unknown"),
    Column("reason", String(20), default="unknown"),  # technical | funding | market | team | regulation | timing | other | unknown
    Column("worked", Text, default="unknown"),
    Column("failed", Text, default="unknown"),
    Column("lessons", Text, default="unknown"),
    Column("assets", Text, default="unknown"),
    Column("viable_now", Text, default="unknown"),
    Column("contact", String(200), default="unknown"),
    Column("sources", JSON, default=list),  # [{memory_id, chunk_id, document_id}]
    Column("concepts", JSON, default=list),
    Column("visibility", String(20), default="programme"),
    Column("owner", String(64), default="system"),
    Column("state", String(20), default="proposed"),  # proposed | published | rejected
    Column("confirmed_by", String(64), default=""),
    Column("created_at", String(40), nullable=False),
)

lessons = Table(
    "lessons", metadata,
    Column("id", String(36), primary_key=True),
    Column("text", Text, nullable=False),
    Column("context", Text, default=""),
    Column("owner", String(64), nullable=False),
    Column("startup", String(120), nullable=True),
    Column("source_memory_id", String(36), nullable=True),  # NULL for lessons published from a private record
    Column("visibility", String(20), default="programme"),
    Column("status", String(20), default="draft"),  # draft | owner_approved | published | rejected
    Column("owner_approved", Boolean, default=False),
    Column("manager_approved", Boolean, default=False),
    Column("helped", Integer, default=0),
    Column("not_helped", Integer, default=0),
    Column("recommended", Integer, default=0),
    Column("created_at", String(40), nullable=False),
)

# ---- Forgotten Knowledge Discovery ---------------------------------------------

discoveries = Table(
    "discoveries", metadata,
    Column("id", String(36), primary_key=True),
    Column("item_id", String(36), nullable=False, index=True),  # the new memory that triggered discovery
    Column("match_type", String(20), nullable=False),  # memory | cemetery | lesson
    Column("match_id", String(36), nullable=False),
    Column("category", String(30), nullable=False),  # past_solution | decision_rediscussed | recurring_problem | cemetery_warning | unused_lesson
    Column("verdict", String(20), nullable=False),  # applicable | not_applicable
    Column("score", Float, default=0.0),
    Column("confidence", Float, default=0.0),
    Column("why", Text, default=""),
    Column("differs", Text, default=""),
    Column("what_done", Text, default=""),
    Column("outcome", Text, default=""),
    Column("evidence", JSON, default=list),  # chunk ids, validated against those supplied
    Column("contact", String(200), default=""),
    Column("engine", String(30), default="heuristic"),
    Column("recipient", String(64), nullable=False),
    Column("feedback", String(20), default=""),  # useful | not_useful
    Column("feedback_by", String(64), default=""),
    Column("created_at", String(40), nullable=False),
    Column("run_id", String(36), nullable=True),
)

notifications = Table(
    "notifications", metadata,
    Column("id", String(36), primary_key=True),
    Column("username", String(64), nullable=False, index=True),
    Column("kind", String(30), nullable=False),
    Column("title", String(300), nullable=False),
    Column("body", Text, default=""),
    Column("link", String(300), default=""),
    Column("ref_id", String(36), nullable=True),
    Column("created_at", String(40), nullable=False),
    Column("read", Boolean, default=False),
)

# ---- Ask Echo -------------------------------------------------------------------

conversations = Table(
    "conversations", metadata,
    Column("id", String(36), primary_key=True),
    Column("username", String(64), nullable=False, index=True),
    Column("title", String(300), nullable=False),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
)

messages = Table(
    "messages", metadata,
    Column("id", String(36), primary_key=True),
    Column("conversation_id", String(36), nullable=False, index=True),
    Column("role", String(12), nullable=False),  # user | assistant
    Column("content", Text, nullable=False),
    Column("meta", JSON, default=dict),  # citations, rewritten query, follow-ups, mode, run id
    Column("created_at", String(40), nullable=False),
)

# ---- operations -----------------------------------------------------------------

revisions = Table(
    "revisions", metadata,
    Column("id", String(36), primary_key=True),
    Column("chunk_id", String(36), nullable=False, index=True),
    Column("before", Text, nullable=False),
    Column("after", Text, nullable=False),
    Column("by", String(64), nullable=False),
    Column("at", String(40), nullable=False),
    Column("note", Text, default=""),
)

llm_calls = Table(
    "llm_calls", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("at", String(40), nullable=False),
    Column("purpose", String(40), nullable=False),
    Column("model", String(120), nullable=False),
    Column("input_tokens", Integer, default=0),
    Column("output_tokens", Integer, default=0),
    Column("cost_usd", Float, default=0.0),
    Column("latency_ms", Integer, default=0),
    Column("ok", Boolean, default=True),
    Column("detail", String(300), default=""),
    Column("cache_key", String(64), default="", index=True),
    Column("response", Text, default=""),
)

runs = Table(
    "runs", metadata,
    Column("id", String(36), primary_key=True),
    Column("experiment", String(60), nullable=False),  # ingestion | retrieval | discovery | evaluation | maintenance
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

# ---- shared knowledge layer (F1–F5) — added alongside the tables above, which are unchanged ----------

entities = Table(  # people, teams (startups), systems, policies, projects, topics
    "entities", metadata,
    Column("id", String(36), primary_key=True),
    Column("type", String(20), nullable=False),  # person | team | system | policy | project | topic
    Column("name", String(200), nullable=False, index=True),
    Column("aliases", JSON, default=list),
    Column("status", String(20), default="unknown"),  # active | departed | unknown (departed only from explicit text)
    Column("status_source_doc", String(36), nullable=True),
    Column("status_span", Text, default=""),
    Column("confidence", Float, default=0.9),
    Column("created_at", String(40), nullable=False),
)

entity_mentions = Table(  # an entity named in a document, with the role it plays there
    "entity_mentions", metadata,
    Column("id", String(36), primary_key=True),
    Column("entity_id", String(36), nullable=False, index=True),
    Column("document_id", String(36), nullable=False, index=True),
    Column("role", String(20), nullable=False),  # author | participant | owner | maintainer | mentioned
    Column("span", Text, default=""),
)

claims = Table(  # one per decision / action / rule / root cause / resolution / risk / dependency / lesson
    "claims", metadata,
    Column("id", String(36), primary_key=True),
    Column("document_id", String(36), nullable=False, index=True),
    Column("chunk_id", String(36), nullable=True),
    Column("memory_id", String(36), nullable=True, index=True),  # when it mirrors an existing memory unit
    Column("kind", String(20), nullable=False),
    Column("text", Text, nullable=False),
    Column("subject", String(300), default=""),
    Column("value", Float, nullable=True),
    Column("unit", String(30), default=""),
    Column("owner", String(200), nullable=True),  # only when named in the text
    Column("due_date", String(10), nullable=True),
    Column("effective_date", String(10), nullable=True),
    Column("status", String(10), default="unknown"),  # open | done | missed | unknown
    Column("status_doc", String(36), nullable=True),
    Column("status_reason", Text, default=""),
    Column("supersedes", JSON, default=list),
    Column("superseded_by", String(36), nullable=True),
    Column("supersede_doc", String(36), nullable=True),
    Column("scope", Text, default=""),
    Column("implicit", Boolean, default=False),
    Column("confidence", Float, default=0.8),
    Column("evidence_span", Text, default=""),
    Column("startup", String(120), nullable=True),
    Column("refs", JSON, default=list),  # policy ids cited in the text (SF-12, LAB-3)
    Column("created_at", String(40), nullable=False),
)

layer_edges = Table(  # supersedes | depends_on | caused_by | owned_by | mentions | conflicts_with
    "layer_edges", metadata,
    Column("id", String(36), primary_key=True),
    Column("from_id", String(36), nullable=False, index=True),
    Column("to_id", String(36), nullable=False, index=True),
    Column("relation", String(20), nullable=False),
    Column("source_doc", String(36), nullable=False, index=True),
    Column("reasoning", Text, default=""),
    Column("confidence", Float, default=0.8),
    Column("created_at", String(40), nullable=False),
)

# ---- wiki, FAQ and chat forks (new tables; the tables above are unchanged) -------------------------

wiki_notes = Table(  # one row per saved revision of an editor's note on a wiki page (an entity)
    "wiki_notes", metadata,
    Column("id", String(36), primary_key=True),
    Column("entity_id", String(36), nullable=False, index=True),
    Column("version", Integer, nullable=False),
    Column("body", Text, nullable=False),
    Column("visibility", String(12), nullable=False),  # private | shared | programme, as for documents
    Column("startup", String(120), nullable=True),
    Column("owner", String(64), nullable=False),
    Column("note", String(300), default=""),  # what changed, or "rollback to vN"
    Column("created_at", String(40), nullable=False),
)

faqs = Table(  # curated question and answer pairs, matched before retrieval in Ask Echo
    "faqs", metadata,
    Column("id", String(36), primary_key=True),
    Column("question", Text, nullable=False),
    Column("answer", Text, nullable=False),
    Column("visibility", String(12), nullable=False),
    Column("startup", String(120), nullable=True),
    Column("owner", String(64), nullable=False),
    Column("sources", JSON, default=list),  # document ids the answer came from
    Column("tags", JSON, default=list),
    Column("hits", Integer, default=0),
    Column("created_at", String(40), nullable=False),
    Column("updated_at", String(40), nullable=False),
)

conversation_forks = Table(  # a conversation started from a point in another one
    "conversation_forks", metadata,
    Column("id", String(36), primary_key=True),
    Column("conversation_id", String(36), nullable=False, index=True),
    Column("parent_id", String(36), nullable=False, index=True),
    Column("from_message_id", String(36), nullable=False),
    Column("username", String(64), nullable=False),
    Column("created_at", String(40), nullable=False),
)

ALL_TABLES = [users, signins, startups, documents, chunks, memories, edges, proposals, decisions, cemetery,
              lessons, discoveries, notifications, conversations, messages, revisions, llm_calls, runs, audit,
              syslog, app_settings, entities, entity_mentions, claims, layer_edges, wiki_notes, faqs,
              conversation_forks]

_engine: Optional[Engine] = None
_lock = threading.Lock()


class SchemaMismatch(RuntimeError):
    """The database already has tables with Echo's names but other columns (for example, from the
    older TRIVORA version). Echo never alters or drops existing tables; it stops with this message."""


def schema_problems(engine) -> List[str]:
    from sqlalchemy import inspect

    insp = inspect(engine)  # an Engine or a Connection
    problems = []
    for t in metadata.sorted_tables:
        if insp.has_table(t.name):
            have = {c["name"] for c in insp.get_columns(t.name)}
            missing = sorted(c.name for c in t.columns if c.name not in have)
            if missing:
                problems.append(f"{t.name} (missing {', '.join(missing[:4])}{' …' if len(missing) > 4 else ''})")
    return problems


_SCHEMA_LOCK_ID = 724519030


# Indexes added after the first release. CREATE INDEX IF NOT EXISTS works on SQLite and Postgres and
# never changes a table's columns. create_all only builds indexes for tables it creates, so these are
# also created on databases made before them.
EXTRA_INDEXES = (
    ("ix_proposals_lookup", "proposals", "kind, source_id, target_id"),
    ("ix_proposals_state", "proposals", "state"),
    ("ix_proposals_target", "proposals", "target_id"),
    ("ix_edges_proposal", "edges", "proposal_id"),
    ("ix_memories_chunk", "memories", "chunk_id"),
    ("ix_memories_status", "memories", "status"),
    ("ix_runs_experiment", "runs", "experiment, started_at"),
)


def _create_extra_indexes(conn) -> None:
    from sqlalchemy import text as _text

    for name, table, cols in EXTRA_INDEXES:
        conn.execute(_text(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})"))


def _pg_schema_complete(engine: Engine) -> bool:
    """One query for every column of every table (instead of ~2 per table through the inspector):
    True when all of Echo's tables already exist with all their columns, the usual case on a warm
    database, so a cold start costs one round trip here."""
    from sqlalchemy import text as _text

    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        have: Dict[str, set] = {}
        for t, c in conn.execute(_text("select table_name, column_name from information_schema.columns "
                                       "where table_schema = current_schema()")):
            have.setdefault(t, set()).add(c)
        idx = {r[0] for r in conn.execute(_text("select indexname from pg_indexes where schemaname = current_schema()"))}
    return (all(t.name in have and {c.name for c in t.columns} <= have[t.name] for t in metadata.sorted_tables)
            and all(name in idx for name, _, _ in EXTRA_INDEXES))


def _create_checked(engine: Engine) -> None:
    if engine.dialect.name == "postgresql" and _pg_schema_complete(engine):
        return
    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            # Several serverless functions can cold-start at once; without this lock two of them run
            # CREATE TABLE together and one fails. Released when the transaction ends.
            from sqlalchemy import text as _text

            conn.execute(_text("select pg_advisory_xact_lock(:k)"), {"k": _SCHEMA_LOCK_ID})
        problems = schema_problems(conn)  # checked before creating anything: a foreign database is left as it was
        if problems:
            raise SchemaMismatch(
                "DATABASE_URL points at a database whose tables belong to another application or to the older "
                "TRIVORA version: " + "; ".join(problems[:6]) + ". Echo does not change existing tables. "
                "Use a new, empty database (or a new Supabase project) for Echo.")
        metadata.create_all(conn)
        _create_extra_indexes(conn)


def _engine_kwargs(url: str) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    elif "psycopg" in url or url.startswith("postgresql"):
        # No server-side prepared statements: Supabase's pooled port (PgBouncer, transaction mode)
        # rejects them. Recycle connections so idle ones dropped by a pooler are not reused.
        kwargs["connect_args"] = {"prepare_threshold": None}
        # Every round trip costs the network distance to the database (e.g. ~80-200 ms between a Vercel
        # region and a database on another coast or continent). A pre-ping before each query doubles
        # that, so it is off; a connection that went stale while the function was frozen is detected
        # by the query itself and retried once on a fresh connection (see _run).
        kwargs["pool_pre_ping"] = False
        kwargs["pool_recycle"] = 300
        s = get_settings()
        kwargs["connect_args"]["connect_timeout"] = max(1, s.DB_CONNECT_TIMEOUT)
        if s.on_vercel:
            # Each function instance keeps its own pool, and frozen instances keep their connections.
            # Many instances x SQLAlchemy's default 15 connections exhausts a Supabase pooler, after which
            # every request fails with OperationalError. Keep each instance's share small.
            kwargs["pool_size"] = max(1, s.DB_POOL_SIZE)
            kwargs["max_overflow"] = max(0, s.DB_MAX_OVERFLOW)
            kwargs["pool_timeout"] = 15
    return kwargs


# What a failed connection most likely means, matched on the driver's message. Only these fixed texts are
# shown to users, never the driver's message itself (it can contain the host and user name).
_CONNECT_HINTS = (
    (("max client", "maxclients", "too many connections", "remaining connection slots", "too many clients"),
     "the database refused new connections because its connection limit is used up. In Supabase, copy the "
     "Transaction pooler URI (port 6543) into DATABASE_URL instead of the Session pooler (port 5432), then redeploy"),
    (("password authentication failed", "tenant or user not found", "authentication failed", "no password supplied"),
     "the database rejected the user name or password in DATABASE_URL"),
    (("could not translate host name", "name or service not known", "nodename nor servname", "no such host",
      "temporary failure in name resolution"),
     "the database host name in DATABASE_URL cannot be found"),
    (("timeout expired", "timed out", "timeout"),
     "the database did not answer in time (the project may be paused, or the host or port is wrong)"),
    (("connection refused",),
     "the database host refused the connection (wrong port, or the database is not running)"),
    (("does not exist",),
     "the database named in DATABASE_URL does not exist"),
    (("ssl",),
     "the secure (SSL) connection to the database failed"),
)


def connection_hint(exc: BaseException) -> Optional[str]:
    """A safe, specific reason for a failed database connection, or None when it is not recognised."""
    text = " ".join(str(a) for a in getattr(exc, "args", ()) or ()) + " " + str(getattr(exc, "orig", "") or "")
    text = text.lower()
    for needles, hint in _CONNECT_HINTS:
        if any(n in text for n in needles):
            return hint
    return None


def get_engine() -> Engine:
    global _engine
    with _lock:
        if _engine is None:
            url = get_settings().database_url
            engine = create_engine(url, **_engine_kwargs(url))
            _create_checked(engine)  # only a checked engine is kept: a failed check is retried, never skipped
            _engine = engine
        return _engine


def reset_engine(url: Optional[str] = None) -> Engine:
    """Point the app at another database (evaluation runs use a throw-away SQLite file)."""
    global _engine
    with _lock:
        url = url or get_settings().database_url
        engine = create_engine(url, **_engine_kwargs(url))
        _create_checked(engine)
        _engine = engine
        return _engine


def round_trip_ms(samples: int = 3) -> float:
    """Median time of a trivial query: the network distance between this server and the database.
    Each Echo request makes several queries, so this is what decides how fast pages feel."""
    import time
    from sqlalchemy import text as _text

    times = []
    for _ in range(samples):
        t = time.perf_counter()
        _run(lambda conn: conn.execute(_text("select 1")).scalar())
        times.append((time.perf_counter() - t) * 1000)
    return round(sorted(times)[len(times) // 2], 1)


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


def _run(fn: Callable[[Any], Any]) -> Any:
    """Run one statement in autocommit mode: a single round trip, with no BEGIN / COMMIT around it
    (a single statement is atomic on its own). If the pooled connection had gone stale, SQLAlchemy
    invalidates the pool and the statement is retried once on a fresh connection."""
    from sqlalchemy.exc import DBAPIError

    for attempt in (1, 2):
        try:
            with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                return fn(conn)
        except DBAPIError as exc:
            if attempt == 2 or not exc.connection_invalidated:
                raise
    return None  # not reached


def rows(stmt) -> List[Dict[str, Any]]:
    return _run(lambda conn: [dict(r._mapping) for r in conn.execute(stmt)])


def one(stmt) -> Optional[Dict[str, Any]]:
    def _one(conn):
        r = conn.execute(stmt).first()
        return dict(r._mapping) if r else None
    return _run(_one)


def scalar(stmt) -> Any:
    return _run(lambda conn: conn.execute(stmt).scalar())


def execute(stmt) -> None:
    _run(lambda conn: conn.execute(stmt))


def insert_row(table: Table, values: Dict[str, Any]) -> Dict[str, Any]:
    execute(insert(table).values(**values))
    return values


def insert_many(table: Table, values: Iterable[Dict[str, Any]]) -> None:
    vals = list(values)
    if vals:
        with get_engine().begin() as conn:
            conn.execute(insert(table), vals)


def update_many(table: Table, values: List[Dict[str, Any]], fields: Iterable[str]) -> None:
    """UPDATE table SET <fields> WHERE id = :id for many rows, in one transaction and one executemany."""
    from sqlalchemy import bindparam

    fields = list(fields)
    if not values:
        return
    stmt = update(table).where(table.c.id == bindparam("_id")).values({f: bindparam("_" + f) for f in fields})
    with get_engine().begin() as conn:
        conn.execute(stmt, [{"_id": v["id"], **{"_" + f: v[f] for f in fields}} for v in values])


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
    "users", "signins", "startups", "documents", "chunks", "memories", "edges", "proposals", "decisions",
    "cemetery", "lessons", "discoveries", "notifications", "conversations", "messages", "revisions",
    "llm_calls", "runs", "audit", "syslog", "app_settings", "entities", "entity_mentions", "claims", "layer_edges",
    "get_engine", "new_id", "utc_now", "iso", "parse_iso", "rows", "one", "scalar", "execute",
    "insert_row", "insert_many", "count", "wipe_all", "select", "update", "delete", "insert",
    "backend_label", "func", "and_", "or_", "literal", "reset_engine",
]
