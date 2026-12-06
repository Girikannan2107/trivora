"""Database connection limits and errors on Vercel, uploads a stopped function left behind, and the demo accounts."""

from datetime import timedelta

from sqlalchemy.exc import OperationalError

from app import db, main, pipeline
from conftest import login


def _op_error(message: str) -> OperationalError:
    return OperationalError("SELECT 1", {}, Exception(message))


def test_connection_errors_name_the_cause_without_the_driver_text():
    cases = {
        "FATAL: Max client connections reached": "Transaction pooler",
        "FATAL: (EMAXCONNSESSION) max clients reached in session mode - max clients are limited to pool_size: 15": "port 6543",
        'FATAL: password authentication failed for user "postgres.abcdef"': "user name or password",
        "could not translate host name \"db.example.supabase.co\" to address": "host name",
        "connection timeout expired": "did not answer in time",
        "Connection refused\n\tIs the server running on host": "refused the connection",
    }
    for raw, expected in cases.items():
        msg = main._safe_message(_op_error(raw))
        assert expected in msg, (raw, msg)
        assert "abcdef" not in msg and "supabase.co" not in msg and "postgres." not in msg
    assert main._safe_message(_op_error("something new")) == (
        "Echo could not start (OperationalError). Check DATABASE_URL and the server logs.")


def test_vercel_keeps_each_instance_pool_small(monkeypatch):
    url = "postgresql+psycopg://u:p@pooler.example:6543/postgres"
    monkeypatch.delenv("VERCEL", raising=False)
    local = db._engine_kwargs(url)
    assert "pool_size" not in local and local["connect_args"]["connect_timeout"] == 10
    monkeypatch.setenv("VERCEL", "1")
    k = db._engine_kwargs(url)
    assert k["pool_size"] == 2 and k["max_overflow"] == 3 and k["pool_timeout"] == 15
    assert k["connect_args"]["prepare_threshold"] is None and k["connect_args"]["connect_timeout"] == 10
    assert "pool_size" not in db._engine_kwargs("sqlite:///x.db")


def test_stalled_upload_is_marked_failed(client, manager):
    r = client.post("/api/documents/text", headers=manager, json={
        "title": "Stalled upload check", "text": "SAMPLE. The stalled upload check decided to retry the sync job "
        "after a timeout, because the pilot lost data twice in October.", "visibility": "programme"})
    assert r.status_code == 200, r.text
    doc = r.json()
    old = db.iso(db.utc_now() - timedelta(hours=1))
    db.execute(db.update(db.documents).where(db.documents.c.id == doc["id"]).values(stage="Processing", created_at=old))
    db.execute(db.update(db.runs).where(db.runs.c.id == doc["run_id"]).values(status="RUNNING", started_at=old))
    sample = db.one(db.select(db.documents.c.id, db.documents.c.stage).where(db.documents.c.sample.is_(True)))

    assert pipeline.close_stalled(older_than_s=300) >= 1
    after = db.one(db.select(db.documents).where(db.documents.c.id == doc["id"]))
    assert after["stage"] == "Failed" and after["error"] == pipeline.STALLED_MESSAGE
    assert db.scalar(db.select(db.runs.c.status).where(db.runs.c.id == doc["run_id"])) == "FAILED"
    assert db.scalar(db.select(db.documents.c.stage).where(db.documents.c.id == sample["id"])) == sample["stage"]

    # a recent upload is left alone, and the failed one can be reprocessed
    assert pipeline.close_stalled(older_than_s=300) == 0
    r = client.post(f"/api/documents/{doc['id']}/reprocess", headers=manager)
    assert r.status_code == 200 and r.json()["stage"] == "Ready"
    client.delete(f"/api/documents/{doc['id']}", headers=manager)


def test_demo_accounts_cannot_be_disabled_or_repassworded(client, admin):
    users = client.get("/api/admin/users", headers=admin).json()["users"]
    by_name = {u["username"]: u for u in users}
    assert by_name["manager"]["demo"] is True
    mid = by_name["manager"]["id"]
    for body in ({"active": False}, {"reset_password": "a-new-password-1"}, {"role": "mentor"}):
        r = client.patch(f"/api/admin/users/{mid}", headers=admin, json=body)
        assert r.status_code == 409 and "demo account" in r.json()["detail"], body
    login(client, "manager")  # the published password still works

    # an account disabled directly in the database is enabled again at start-up, password untouched
    db.execute(db.update(db.users).where(db.users.c.username == "manager").values(active=False))
    assert main.restore_demo_accounts() == 1
    login(client, "manager")
    audit = client.get("/api/admin/audit", headers=admin).json()["entries"]
    assert any(e["action"] == "Account enabled" and e["object"] == "manager" and e["username"] == "system" for e in audit)


def test_other_accounts_can_still_be_disabled(client, admin):
    r = client.post("/api/admin/users", headers=admin, json={"username": "tempmentor", "full_name": "Temp Mentor",
                                                             "role": "mentor", "password": "longpassword1",
                                                             "startups": ["LearnLoop"]})
    assert r.status_code == 200
    r = client.patch(f"/api/admin/users/{r.json()['id']}", headers=admin, json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
