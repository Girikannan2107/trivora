"""Paste-text form errors, and the database round trips that decide speed on Vercel."""

from sqlalchemy import event

from app import db, governance


def test_paste_text_without_title_takes_the_first_line(client, founder):
    text = ("SAMPLE. Leela Menon: For the 10 new vans we have two options.\n"
            "Arjun Nair: Let's go with option B because of what happened last Tuesday.")
    r = client.post("/api/documents/text", headers=founder,
                    json={"title": "", "text": text, "visibility": "private", "startup": "AgroSense"})
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "SAMPLE. Leela Menon: For the 10 new vans we have two options."
    assert client.delete(f"/api/documents/{r.json()['id']}", headers=founder).status_code == 200


def test_validation_errors_are_plain_sentences(client, founder):
    r = client.post("/api/documents/text", headers=founder, json={"text": "too short"})
    assert r.status_code == 422
    assert r.json()["detail"] == "Text must be at least 20 characters."
    r = client.post("/api/documents/text", headers=founder,
                    json={"text": "x" * 30, "doc_date": "05-12-2026"})
    assert r.json()["detail"] == "Document date must be a date (YYYY-MM-DD)."


def _count_statements(fn):
    seen = []
    listener = lambda conn, cur, stmt, *a: seen.append(stmt.split()[0].upper())  # noqa: E731
    event.listen(db.get_engine(), "before_cursor_execute", listener)
    try:
        fn()
    finally:
        event.remove(db.get_engine(), "before_cursor_execute", listener)
    return seen


def test_a_read_is_one_statement_without_begin_or_commit(client):
    seen = _count_statements(lambda: db.count(db.documents))
    assert seen == ["SELECT"]


def test_settings_are_read_once_per_request_burst(client):
    governance._settings_cache.clear()
    seen = _count_statements(lambda: [governance.setting("llm_enabled") for _ in range(10)])
    assert len(seen) == 1


def test_settings_change_is_visible_at_once(client, admin):
    before = governance.setting("discovery_candidates")
    r = client.put("/api/admin/settings", headers=admin, json={"values": {"discovery_candidates": before + 1}})
    assert r.status_code == 200, r.text
    assert governance.setting("discovery_candidates") == before + 1
    client.put("/api/admin/settings", headers=admin, json={"values": {"discovery_candidates": before}})
    assert governance.setting("discovery_candidates") == before


def test_engines_report_database_round_trip(client, admin):
    d = client.get("/api/admin/engines", headers=admin).json()["database"]
    assert d["round_trip_ms"] >= 0
