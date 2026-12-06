"""Vercel-only deployment: start-up checks and SAMPLE loading in resumable slices.

Each case runs in a fresh Python process, because settings and the database engine are cached
per process (exactly as in a Vercel function)."""

import json
import os
import subprocess
import sys
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
CLEAR = ("DATABASE_URL", "POSTGRES_URL", "POSTGRES_URL_NON_POOLING", "SESSION_SECRET", "JWT_SECRET", "VERCEL",
         "VERCEL_ENV", "APP_ENV", "ALLOW_EPHEMERAL_DB", "GEMMA_API_KEY", "EMBEDDING_API_KEY", "TRANSLATOR_API_KEY",
         "MLFLOW_TRACKING_URI", "ECHO_BACKGROUND_SEED")


def _run(code: str, **env) -> dict:
    e = {k: v for k, v in os.environ.items() if k not in CLEAR}
    e.update({k: str(v) for k, v in env.items()})
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=e, capture_output=True, text=True,
                         timeout=600)
    assert out.returncode == 0, out.stderr[-3000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


VERCEL_CALL = r"""
import json, sys
sys.path.insert(0, %r)
import importlib.util
spec = importlib.util.spec_from_file_location("vercel_entry", %r)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
from fastapi.testclient import TestClient
c = TestClient(mod.app)
r = c.get("/api/meta")
print(json.dumps({"status": r.status_code, "detail": r.json().get("detail", ""), "retry": r.headers.get("retry-after")}))
""" % (ROOT, os.path.join(ROOT, "api", "index.py"))


def test_vercel_without_database_url_names_the_setting():
    r = _run(VERCEL_CALL, VERCEL="1", VERCEL_ENV="production", SESSION_SECRET="x" * 40)
    assert r["status"] == 503
    assert "DATABASE_URL is not set" in r["detail"]


def test_vercel_without_session_secret_names_the_setting():
    db = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "e.db")
    r = _run(VERCEL_CALL, VERCEL="1", VERCEL_ENV="preview", DATABASE_URL=db)
    assert r["status"] == 503
    assert "SESSION_SECRET is not set" in r["detail"]
    assert db not in r["detail"]


def test_postgres_url_from_vercel_integration_is_used_and_cleaned():
    r = _run("import json; from app.config import get_settings as g; print(json.dumps({'u': g().database_url}))",
             POSTGRES_URL="postgres://u:p@h:6543/postgres?sslmode=require&supa=base-pooler.x&pgbouncer=true")
    assert r["u"] == "postgresql+psycopg://u:p@h:6543/postgres?sslmode=require"


SLICES = r"""
import json
from app import db
from app.seed import seed_step, _sample_docs, _seed_state
from app.main import settings
db.get_engine()
steps = []
for _ in range(200):
    done = seed_step(budget_s=0)          # the smallest slice: one document per call
    steps.append(db.count(db.documents))
    if done:
        break
again = seed_step(budget_s=0)
names = [r["filename"] for r in db.rows(db.select(db.documents.c.filename))]
print(json.dumps({"steps": steps, "expected": len(_sample_docs()), "state": _seed_state(), "again": again,
                  "dupes": len(names) - len(set(names)), "users": db.count(db.users)}))
"""


def test_seed_loads_in_resumable_slices_without_duplicates():
    db = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "e.db")
    r = _run(SLICES, DATABASE_URL=db, SESSION_SECRET="x" * 40)
    assert r["steps"][0] == 1 and len(r["steps"]) >= r["expected"]  # one document per slice
    assert r["steps"][-1] == r["expected"] and r["state"] == "complete" and r["again"] is True
    assert r["dupes"] == 0 and r["users"] > 0


RESUME_STUCK = r"""
import json
from app import db
from app.seed import seed_step, _sample_docs
db.get_engine()
seed_step(budget_s=0); seed_step(budget_s=0)
# simulate a function stopped in the middle of processing the second document
first = db.rows(db.select(db.documents.c.id).order_by(db.documents.c.created_at))[-1]["id"]
db.execute(db.update(db.documents).where(db.documents.c.id == first).values(stage="Processing"))
db.execute(db.delete(db.chunks).where(db.chunks.c.document_id == first))
while not seed_step(budget_s=5):
    pass
row = db.one(db.select(db.documents.c.stage).where(db.documents.c.id == first))
n = db.count(db.chunks, db.chunks.c.document_id == first)
print(json.dumps({"stage": row["stage"], "chunks": n, "docs": db.count(db.documents), "expected": len(_sample_docs())}))
"""


def test_seed_finishes_a_document_left_half_processed():
    db = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "e.db")
    r = _run(RESUME_STUCK, DATABASE_URL=db, SESSION_SECRET="x" * 40)
    assert r["stage"] == "Ready" and r["chunks"] > 0 and r["docs"] == r["expected"]


def test_seed_lock_lets_only_one_loader_run():
    db = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "e.db")
    r = _run(r"""
import json
from app import db
from app.seed import _seed_lock
db.get_engine()
with _seed_lock() as a:
    with _seed_lock() as b:
        print(json.dumps({"a": a, "b": b}))
""", DATABASE_URL=db, SESSION_SECRET="x" * 40)
    assert r == {"a": True, "b": False}


def test_vercel_function_answers_503_with_retry_while_loading():
    db = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "e.db")
    code = VERCEL_CALL.replace('r = c.get("/api/meta")',
                               'import app.main as m\n_orig = m.ensure_ready\nm.ensure_ready = lambda: _orig(budget_s=0)\n'
                               'r = c.get("/api/meta")')
    r = _run(code, VERCEL="1", VERCEL_ENV="production", SESSION_SECRET="x" * 40, DATABASE_URL=db,
             ALLOW_EPHEMERAL_DB="true")
    assert r["status"] == 503 and r["retry"] == "3" and "loading" in r["detail"], r
