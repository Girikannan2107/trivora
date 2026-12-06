"""A large upload is read and embedded over several requests, each within a time budget, and ends exactly
as if it had been processed in one go."""

from app import db, pipeline
from app.config import get_settings


def _text(n: int, tag: str) -> str:
    parts = [f"# Large upload check {tag} (SAMPLE)"]
    for i in range(n):
        parts.append(f"## Item {i + 1}: {tag} sync job {i}\nSAMPLE. On review {i} the {tag} team decided to move the "
                     f"sync job {i} to a nightly batch because the pilot lost readings {i % 5 + 1} times. "
                     f"Lesson: test sync job {i} on low bandwidth before the {tag} launch.")
    return "\n\n".join(parts)


def _statements(doc_id: str) -> set:
    return {(m["kind"], m["statement"]) for m in db.rows(db.select(db.memories).where(db.memories.c.document_id == doc_id))}


def test_large_upload_continues_over_requests(client, manager, monkeypatch):
    whole = client.post("/api/documents/text", headers=manager, json={
        "title": "Large upload whole", "text": _text(60, "alpha"), "visibility": "programme"}).json()
    assert whole["stage"] == "Ready" and whole["progress"] is None
    expected = _statements(whole["id"])
    client.delete(f"/api/documents/{whole['id']}", headers=manager)  # so the second copy is not a duplicate of it

    monkeypatch.setattr(get_settings(), "INGEST_BUDGET_S", 1e-6)  # every request runs out of time at once
    r = client.post("/api/documents/text", headers=manager, json={
        "title": "Large upload sliced", "text": _text(60, "alpha") + "\n", "visibility": "programme"})
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["stage"] == "Processing" and doc["progress"]["phase"] == "extract"
    assert doc["progress"] == {"phase": "extract", "done": 1, "total": 60}
    assert pipeline.has_saved_work(doc["id"])
    # not searchable while it is processing
    assert db.scalar(db.select(db.func.count()).select_from(db.chunks).where(db.chunks.c.document_id == doc["id"])) == 0

    phases, calls = [], 0
    while doc["progress"] is not None:
        calls += 1
        assert calls < 200
        doc = client.post(f"/api/documents/{doc['id']}/continue", headers=manager).json()
        phases.append((doc["progress"] or {}).get("phase"))
    assert doc["stage"] == "Ready", doc
    assert "index" in phases and phases[-1] is None
    assert not pipeline.has_saved_work(doc["id"])
    assert _statements(doc["id"]) == expected and expected
    n_chunks = db.scalar(db.select(db.func.count()).select_from(db.chunks).where(db.chunks.c.document_id == doc["id"]))
    assert n_chunks == 60
    runs = db.rows(db.select(db.runs.c.status).where(db.runs.c.name.like("Ingest · Large upload sliced%")))
    assert sum(1 for r in runs if r["status"] == "PAUSED") == calls and runs and any(r["status"] == "FINISHED" for r in runs)
    # once done, "continue" is a no-op
    assert client.post(f"/api/documents/{doc['id']}/continue", headers=manager).json()["progress"] is None
    client.delete(f"/api/documents/{doc['id']}", headers=manager)


def test_abandoned_large_upload_resumes_on_reprocess(client, manager, monkeypatch):
    monkeypatch.setattr(get_settings(), "INGEST_BUDGET_S", 1e-6)
    doc = client.post("/api/documents/text", headers=manager, json={
        "title": "Large upload abandoned", "text": _text(8, "beta"), "visibility": "programme"}).json()
    assert doc["stage"] == "Processing"
    # a recent pause is not mistaken for a stalled upload
    assert pipeline.close_stalled(older_than_s=300) == 0
    # the page was closed: much later the upload is marked failed, with its saved part kept
    assert pipeline.close_stalled(older_than_s=-1) >= 1
    failed = db.one(db.select(db.documents).where(db.documents.c.id == doc["id"]))
    assert failed["stage"] == "Failed" and pipeline.has_saved_work(doc["id"])

    monkeypatch.setattr(get_settings(), "INGEST_BUDGET_S", 0)
    r = client.post(f"/api/documents/{doc['id']}/reprocess", headers=manager)
    assert r.status_code == 200 and r.json()["stage"] == "Ready" and r.json()["progress"] is None
    last = db.one(db.select(db.runs).where(db.runs.c.id == r.json()["run_id"]))
    assert last["name"].endswith("(continued)")
    assert [s["status"] for s in last["steps"][1:4]] == ["skipped"] * 3
    client.delete(f"/api/documents/{doc['id']}", headers=manager)


def test_other_users_cannot_continue_an_upload(client, manager, founder, monkeypatch):
    monkeypatch.setattr(get_settings(), "INGEST_BUDGET_S", 1e-6)
    doc = client.post("/api/documents/text", headers=manager, json={
        "title": "Large upload private", "text": _text(4, "gamma"), "visibility": "private"}).json()
    r = client.post(f"/api/documents/{doc['id']}/continue", headers=founder)
    assert r.status_code in (403, 404)
    monkeypatch.setattr(get_settings(), "INGEST_BUDGET_S", 0)
    client.delete(f"/api/documents/{doc['id']}", headers=manager)


def test_steps_are_written_while_the_run_is_going():
    from app.tracking import tracked

    with tracked("ingestion", "live step check", live=True) as run:
        with run.step("first"):
            pass
        stored = db.one(db.select(db.runs.c.steps, db.runs.c.status).where(db.runs.c.id == run.id))
        assert stored["status"] == "RUNNING" and [s["name"] for s in stored["steps"]] == ["first"]
