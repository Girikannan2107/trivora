import os
import sys
import tempfile

import pytest

_DB = os.path.join(tempfile.mkdtemp(prefix="echo-test-"), "test.db")
# ECHO_TEST_DATABASE_URL runs the suite against Postgres (use an empty, throwaway database)
os.environ["DATABASE_URL"] = os.environ.get("ECHO_TEST_DATABASE_URL") or "sqlite:///" + _DB
os.environ["SESSION_SECRET"] = "test-secret-not-for-production-0123456789"
os.environ["AUTO_SEED_DEMO"] = "true"
os.environ["SHOW_DEMO_LOGINS"] = "true"
for k in ("VERCEL", "VERCEL_ENV", "POSTGRES_URL", "POSTGRES_URL_NON_POOLING", "ALLOW_EPHEMERAL_DB", "APP_ENV",
          "GEMMA_API_KEY", "GEMMA_API_URL", "EMBEDDING_API_KEY", "TRANSLATOR_API_KEY", "MLFLOW_TRACKING_URI",
          "CORS_ORIGINS"):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PASSWORD = "echo2026"
SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "sample")


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        c.get("/api/meta")  # triggers table creation and the SAMPLE seed
        yield c


def login(client, username, password=PASSWORD):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    client.cookies.clear()  # each test sends its own session explicitly
    return {"X-Echo-Session": r.json()["token"]}


@pytest.fixture(scope="session")
def manager(client):
    return login(client, "manager")


@pytest.fixture(scope="session")
def admin(client):
    return login(client, "admin")


@pytest.fixture(scope="session")
def mentor(client):
    return login(client, "mentor")


@pytest.fixture(scope="session")
def founder(client):
    return login(client, "founder")


@pytest.fixture(scope="session")
def paykirana(client):
    return login(client, "paykirana")
