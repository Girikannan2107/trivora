SAMPLE = """FinSetu — weekly mentor sync, cohort 7.
Decision: we will move rural merchant onboarding to assisted WhatsApp flows because field agents
reported that app installs fail on low-end Android phones with less than 2 GB storage.
Lesson: offline-first sync is mandatory for kirana stores since connectivity drops during peak hours.
Risk: the RBI digital lending guidelines may require explicit consent screens before credit pulls,
because the sandbox approval letter only covers payments, not lending.
"""


def test_health_and_meta(client):
    assert client.get("/api/health").json()["status"] == "ok"
    meta = client.get("/api/meta").json()
    assert meta["demo"] if "demo" in meta else meta


def test_auth_guards(client, analyst, learner, admin):
    assert client.get("/api/home").status_code == 401
    assert client.get("/api/admin/engines", headers=analyst).status_code == 403
    assert client.get("/api/review", headers=learner).status_code == 403
    assert client.get("/api/admin/engines", headers=admin).status_code == 200
    # an admin cannot open the workspace tab, and the reverse
    r = client.post("/api/auth/login", json={"username": "admin", "password": "trivora2026", "workspace": "workspace"})
    assert r.status_code == 403
    r = client.post("/api/auth/login", json={"username": "mentor", "password": "wrong-password", "workspace": "workspace"})
    assert r.status_code == 401


def test_ingest_text_creates_tracked_run(client, analyst, admin):
    r = client.post("/api/ingest/text", headers=analyst, json={
        "title": "FinSetu mentor sync 7", "project_name": "FinSetu", "team_name": "Fintech",
        "content": SAMPLE})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["memories"], body
    run = client.get(f"/api/admin/runs/{body['run_id']}", headers=admin).json()
    names = [s["name"] for s in run["steps"]]
    assert names[0] == "Upload" and any(n.startswith("Index") for n in names), names


def test_review_confirm_and_undo(client, analyst, admin):
    cases = client.get("/api/review", headers=analyst).json()
    items = cases["cases"] if isinstance(cases, dict) else cases
    open_ = [c for c in items if c["state"] == "open"]
    assert open_, "seed should leave open review cases"
    pid = open_[0]["id"]
    # administrators record no decisions
    assert client.post(f"/api/review/{pid}/decide", headers=admin, json={"decision": "confirm"}).status_code == 403
    # need_info requires a note
    assert client.post(f"/api/review/{pid}/decide", headers=analyst, json={"decision": "need_info"}).status_code in (400, 422)
    r = client.post(f"/api/review/{pid}/decide", headers=analyst, json={"decision": "confirm", "note": "Confirmed in test"})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/review/{pid}", headers=analyst).json()["state"] == "confirmed"
    assert client.post("/api/review/undo", headers=analyst).status_code == 200
    assert client.get(f"/api/review/{pid}", headers=analyst).json()["state"] == "open"


def test_deja_vu_and_ask(client, learner):
    r = client.post("/api/deja-vu", headers=learner, json={"query_text": "WhatsApp ordering for cold storage farmers"})
    assert r.status_code == 200, r.text
    assert r.json()["alerts"]
    r = client.post("/api/ask", headers=learner, json={"question": "What did we learn about freemium pricing?"})
    assert r.status_code == 200, r.text
    assert r.json()["answer"]


def test_learn_spaces_and_courses(client, learner):
    spaces = client.get("/api/learn/spaces", headers=learner)
    assert spaces.status_code == 200
    courses = client.get("/api/learn/courses", headers=learner).json()
    assert courses
    cid = courses[0]["id"]
    assert client.get(f"/api/learn/courses/{cid}", headers=learner).status_code == 200


def test_settings_and_audit_chain(client, admin):
    r = client.put("/api/admin/settings", headers=admin, json={"values": {"deja_vu_threshold": 0.35}})
    assert r.status_code == 200, r.text
    bad = client.put("/api/admin/settings", headers=admin, json={"values": {"ppr_damping": 7}})
    assert bad.status_code in (400, 422)
    chain = client.get("/api/admin/audit/verify", headers=admin).json()
    assert chain["intact"] is True
