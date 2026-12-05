import os
import sys
import tempfile

import pytest

_DB = os.path.join(tempfile.mkdtemp(prefix="trivora-test-"), "test.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _DB
os.environ["JWT_SECRET"] = "test-secret-not-for-production-0123456789"
os.environ["AUTO_SEED_DEMO"] = "true"
for k in ("GEMMA_API_KEY", "EMBEDDING_API_KEY", "MLFLOW_TRACKING_URI"):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PASSWORD = "trivora2026"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def _login(client, username, workspace="workspace"):
    r = client.post("/api/auth/login", json={"username": username, "password": PASSWORD, "workspace": workspace})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="session")
def analyst(client):
    return _login(client, "mentor")


@pytest.fixture(scope="session")
def learner(client):
    return _login(client, "founder")


@pytest.fixture(scope="session")
def admin(client):
    return _login(client, "admin", "admin")
