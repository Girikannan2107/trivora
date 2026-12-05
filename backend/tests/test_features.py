"""Acceptance tests T1–T7 for F1–F5, adapted to the incubation-hub SAMPLE data, plus envelope,
routing, throttling and permission checks. Existing behaviour is covered by test_api.py and by T7."""

import os
import subprocess
import sys

from conftest import SAMPLE

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cites(env, filename_part):
    return any(filename_part in e["filename"] for it in env["items"] for e in it["evidence"])


def _envelope_ok(env):
    assert set(env) >= {"mode", "summary", "items", "existing_feature_output", "warnings", "not_found"}
    for it in env["items"]:
        assert it["evidence"] and all(e["filename"] and e["date"] for e in it["evidence"]), it
        assert it["confidence"] >= 0.60
        assert it["label"] == ("fact" if it["confidence"] >= 0.85 else "possible")


# T1 — Déjà Vu: a draft about a gateway that loses its uplink at night recalls VitalLink's fix
def test_t1_deja_vu_recalls_past_fix(client, manager):
    draft = ("Our soil sensor gateways go silent every night and the readings are lost until morning; "
             "we are adding a retry loop on the 4G modem upload to fix it.")
    env = client.post("/api/radar", json={"text": draft, "session_id": "t1"}, headers=manager).json()
    _envelope_ok(env)
    f1 = [i for i in env["items"] if i.get("feature") == "F1"]
    assert f1, env
    assert f1[0]["confidence"] >= 0.80
    assert "vitallink-04-field-report-telemetry-fix" in f1[0]["evidence"][0]["filename"]
    assert "watchdog" in f1[0]["claim"] and "Lesson:" in f1[0]["claim"]


def test_t1_radar_waits_for_twelve_words_and_throttles(client, manager):
    short = client.post("/api/radar", json={"text": "gateway drops at night", "session_id": "t1b"}, headers=manager).json()
    assert short["items"] == []
    draft = ("Our soil sensor gateways go silent every night and the readings are lost until morning; "
             "we are adding a retry loop on the 4G modem upload.")
    first = client.post("/api/radar", json={"text": draft, "session_id": "t1b"}, headers=manager).json()
    again = client.post("/api/radar", json={"text": draft, "session_id": "t1b"}, headers=manager).json()
    assert any(i.get("feature") == "F1" for i in first["items"])
    assert not any(i.get("feature") == "F1" for i in again["items"])  # max one alert per 10 s
    assert again["warnings"]
    claim_id = next(i["claim_id"] for i in first["items"] if i.get("feature") == "F1")
    client.post("/api/radar/dismiss", json={"session_id": "t1c", "claim_id": claim_id}, headers=manager)
    dismissed = client.post("/api/radar", json={"text": draft, "session_id": "t1c"}, headers=manager).json()
    assert not any(i.get("claim_id") == claim_id for i in dismissed["items"])  # never repeat a dismissed alert


# T2 — Guardrail: the old INR 50,000 seed-fund limit is outdated (implicit supersession → INR 20,000)
def test_t2_guardrail_flags_outdated_limit(client, manager):
    draft = "Reminder for all founders: you can approve seed-fund purchases up to INR 50,000 without sign-off."
    env = client.post("/api/radar", json={"text": draft, "session_id": "t2", "paused": True}, headers=manager).json()
    w = [i for i in env["items"] if i.get("feature") == "F2a"]
    assert w, env
    assert "20,000" in w[0]["claim"] and "2026-11-01" in w[0]["claim"]
    assert w[0]["implicit"] is True and 0.85 <= w[0]["confidence"] < 0.9
    assert _cites(env, "hub-06-finance-review") and _cites(env, "hub-05-seed-fund-policy")


def test_t2_guardrail_flags_superseded_decision(client, manager):
    draft = "PayKirana will offer credit lines to kirana stores through Northbank's partner lending API next quarter."
    env = client.post("/api/radar", json={"text": draft, "session_id": "t2b", "paused": True}, headers=manager).json()
    w = [i for i in env["items"] if i.get("type") == "reuses_superseded_decision"]
    assert w and "CrediLink" in w[0]["claim"]


# T3 — Autopsy: PayKirana leaving Northbank is REVERSED, citing both decision documents
def test_t3_autopsy_reversed(client, manager):
    env = client.get("/api/autopsy", params={"q": "Why did PayKirana leave Northbank?"}, headers=manager).json()
    _envelope_ok(env)
    assert env["verdict"] == "REVERSED"
    assert _cites(env, "paykirana-01-decision-northbank-api") and _cites(env, "paykirana-04-board-note")
    steps = {i["step"] for i in env["items"]}
    assert {"original_context", "alternatives_rejected", "what_happened", "verdict", "lesson"} <= steps


def test_t3_ask_answer_unchanged_with_autopsy_attached(client, manager):
    from app import ask as ask_mod
    from app import db

    q = "Why did PayKirana switch away from Northbank?"
    user = db.one(db.select(db.users).where(db.users.c.username == "manager"))
    plain = ask_mod.ask(user, q, save=False)
    res = client.post("/api/ask", json={"question": q}, headers=manager).json()
    assert res["answer"] == plain["answer"]  # E2 output untouched
    assert res["extras"]["autopsy"]["verdict"] == "REVERSED"


# T4 — Bus factor: the investor CRM has one active maintainer → HIGH
def test_t4_bus_factor_high(client, manager):
    env = client.get("/api/busfactor", params={"q": "Who is the single point of failure for the investor CRM?"},
                     headers=manager).json()
    _envelope_ok(env)
    top = env["items"][0]
    assert top["unit"] == "investor CRM" and top["risk"] == "HIGH" and top["bus_factor"] == 1
    assert top["active_people"] == ["Meera Iyer"] and top["departed_people"] == ["Rohan Das"]
    assert top["dependent_projects"] == ["AgroSense", "LearnLoop", "PayKirana"]


def test_t4_departure_only_from_explicit_text(client, manager):
    env = client.get("/api/busfactor", headers=manager).json()
    departed = {p for it in env["items"] for p in it["departed_people"]}
    assert departed == {"Rohan Das"}


# T5 — Upload: the night-operations review shows Meera's enrolment-email action was missed
def test_t5_upload_flags_missed_action(client, manager):
    path = os.path.join(SAMPLE, "f4", "hub-09-maker-lab-night-review.md")
    with open(path, "rb") as fh:
        r = client.post("/api/documents", headers=manager, files={"file": ("hub-09-maker-lab-night-review.md", fh)},
                        data={"title": "Maker lab night operations review", "visibility": "programme",
                              "doc_date": "2026-11-21"})
    assert r.status_code == 200, r.text
    env = r.json()["f4"]
    _envelope_ok(env)
    missed = [i for i in env["items"] if i["kind"] == "missed_action"]
    assert missed, env
    assert "Meera Iyer" in missed[0]["claim"] and "2026-11-06" in missed[0]["claim"]  # "by Friday" from 2026-11-03
    assert abs(missed[0]["confidence"] - 0.80) < 1e-9
    assert _cites(env, "hub-08-lab-access") and _cites(env, "hub-09-maker-lab")
    report = client.get(f"/api/layer/documents/{r.json()['id']}/report", headers=manager).json()
    assert report["mode"] == "F4" and "e3_conflict_check" in report["existing_feature_output"]


def test_f4_actions_have_named_owner_and_resolved_due(client, manager):
    acts = client.get("/api/layer/claims", params={"kind": "action"}, headers=manager).json()
    by_task = {a["text"]: a for a in acts}
    meera = next(a for t, a in by_task.items() if "biometric enrolment" in t)
    assert meera["owner"] == "Meera Iyer" and meera["due_date"] == "2026-11-06"
    assert all(a["owner"] is None or a["owner"] in a["evidence_span"] or a["evidence_span"].startswith("Action: I")
               for a in acts)


# T6 — Time machine: PayKirana's credit lines in order, with a working snapshot
def test_t6_replay_in_order_with_snapshot(client, manager):
    env = client.get("/api/replay", params={"topic": "PayKirana credit lines", "as_of": "2026-03-15"},
                     headers=manager).json()
    _envelope_ok(env)
    ev = env["data"]["events"]
    dates = [e["date"] for e in ev]
    assert dates == sorted(dates)
    north = next(i for i, e in enumerate(ev) if "Northbank's partner lending API" in e["event"])
    switch = next(i for i, e in enumerate(ev) if "switching from Northbank" in e["event"])
    assert north < switch and ev[switch]["type"] == "change/reversal"
    snap = [s["claim"] for s in env["data"]["snapshot"]["state"]]
    assert any("Northbank's partner lending API" in s for s in snap)
    assert not any("CrediLink" in s for s in snap)
    now = client.get("/api/replay", params={"topic": "PayKirana credit lines"}, headers=manager).json()
    assert next(e for e in now["data"]["events"] if "Northbank's partner lending API" in e["event"])["struck"]


# Routing (section 3)
def test_router_keeps_existing_output(client, manager):
    env = client.post("/api/assist", json={"event": "question", "text": "Timeline of PayKirana credit lines"},
                      headers=manager).json()
    assert env["mode"] == "F5" and env["existing_feature_output"]["answer"]
    env = client.post("/api/assist", json={"event": "question", "text": "What lesson did the hub learn at the Demo Day retrospective?"},
                      headers=manager).json()
    assert env["mode"] == "existing" and "metrics" in env["existing_feature_output"]["answer"]


# Permissions: the layer follows document visibility
def test_layer_respects_visibility(client, founder, manager):
    r = client.post("/api/documents/text", headers=manager, json={
        "title": "Private ops note", "visibility": "private", "doc_date": "2026-11-28",
        "text": "Action: Meera Iyer to rotate the investor CRM password by 30 November 2026.\n"
                "Founders may approve travel claims up to INR 9,000 without sign-off."})
    assert r.status_code == 200, r.text
    mine = client.get("/api/layer/claims", headers=founder).json()
    assert not any(c["document_id"] == r.json()["id"] for c in mine)
    env = client.post("/api/radar", json={"text": "Founders may approve travel claims up to INR 20,000 without any sign-off at all.",
                                          "session_id": "vis", "paused": True}, headers=founder).json()
    assert not _cites(env, "Private ops note")


# T7 — regression: every existing output on the SAMPLE set is unchanged
def test_t7_existing_outputs_unchanged():
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    r = subprocess.run([sys.executable, "-m", "app.regression", "--check"], cwd=BACKEND, env=env,
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]


# Found in manual testing: "chargers, because" was read as a money amount and crashed F4 for the document
def test_f4_money_parser_ignores_rs_inside_words():
    from app.layer import value_of

    assert value_of("charge at the depot instead of public chargers, because they cost more") == (None, "")
    assert value_of("up to INR 20,000") == (20000.0, "INR") and value_of("Rs. 5 lakh") == (500000.0, "INR")


# Found by fuzzing every endpoint: these returned 500 instead of a clear client error
def test_damaged_files_and_empty_dates_are_client_errors(client, manager):
    for name, data in [("broken.pdf", b"%PDF-1.4 garbage"), ("broken.docx", b"PK\x03\x04garbage"), ("broken.pptx", b"not a zip")]:
        r = client.post("/api/documents", headers=manager, files={"file": (name, data)},
                        data={"title": name, "visibility": "private"})
        assert r.status_code == 422 and "could not be read" in r.json()["detail"], (name, r.status_code, r.text)
    assert client.get("/api/memory/facts", params={"as_of": ""}, headers=manager).status_code == 400


def test_radar_session_state_is_bounded():
    from app import features

    saved = dict(features._radar_state)
    try:
        features._radar_state.clear()
        old = features.RADAR_MAX_SESSIONS
        features.RADAR_MAX_SESSIONS = 50
        for i in range(200):
            with features._radar_lock:
                features._radar_session({"username": "u"}, f"tab-{i}" + "x" * 500)
        assert len(features._radar_state) <= 50
        assert all(len(k[1]) <= 64 for k in features._radar_state)
    finally:
        features.RADAR_MAX_SESSIONS = old
        features._radar_state.clear()
        features._radar_state.update(saved)


def test_foreign_database_is_refused_and_left_untouched(tmp_path):
    import sqlalchemy as sa
    from app import db

    path = tmp_path / "old.db"
    eng = sa.create_engine(f"sqlite:///{path}")
    with eng.begin() as c:  # an older app's "users" table with other columns
        c.execute(sa.text("create table users (id varchar primary key, login varchar)"))
    before = path.read_bytes()
    try:
        db._create_checked(eng)
        raise AssertionError("expected SchemaMismatch")
    except db.SchemaMismatch as exc:
        assert "users (missing" in str(exc)
    assert path.read_bytes() == before and sa.inspect(eng).get_table_names() == ["users"]
