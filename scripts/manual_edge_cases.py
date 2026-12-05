"""Manual edge-case probe: loads the 10 SAMPLE documents in data/sample/manual into a fresh
SQLite database (with the normal SAMPLE seed), then asks the 10 edge-case questions of the
running API and prints raw results as JSON. No model keys are used (heuristic paths)."""

import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(prefix="echo-manual-"), "m.db")
os.environ["SESSION_SECRET"] = "manual-test-secret-0123456789abcdef"
os.environ["AUTO_SEED_DEMO"] = "true"
for k in ("GEMMA_API_KEY", "GEMMA_API_URL", "EMBEDDING_API_KEY", "TRANSLATOR_API_KEY", "MLFLOW_TRACKING_URI"):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.join(ROOT, "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

MAN = os.path.join(ROOT, "data", "sample", "manual")
DOCS = [  # file, title, date, visibility, uploader
    ("m01-greenhaul-architecture-policy.md", "GreenHaul architecture policy AP-2", "2026-02-10", "shared", "greenhaul"),
    ("m02-greenhaul-engineering-memo-timeseries.md", "GreenHaul memo: telemetry storage", "2026-09-15", "shared", "greenhaul"),
    ("m03-greenhaul-weekly-meeting-banter.txt", "GreenHaul weekly meeting", "2026-10-06", "shared", "greenhaul"),
    ("m04-greenhaul-hr-disciplinary-note-private.md", "GreenHaul HR driver conduct note", "2026-10-20", "private", "manager"),
    ("m05-greenhaul-standup-notes-routine.md", "GreenHaul stand-up 14 Oct", "2026-10-14", "shared", "greenhaul"),
    ("m06-greenhaul-slack-van-options.txt", "GreenHaul Slack: van options", "2026-07-21", "shared", "greenhaul"),
    ("m07-greenhaul-flawed-market-sizing-pii.md", "GreenHaul market sizing draft", "2026-08-05", "shared", "greenhaul"),
    ("m08-greenhaul-route-planner-dependencies.md", "GreenHaul route planner dependencies", "2026-10-25", "shared", "greenhaul"),
    ("m09-greenhaul-voltline-rename.md", "Project Voltline status", "2026-03-02", "shared", "greenhaul"),
    ("m10-greenhaul-pricing-call-no-notes.md", "GreenHaul partner call log", "2026-11-10", "shared", "greenhaul"),
]
out = {}


def login(c, u):
    r = c.post("/api/auth/login", json={"username": u, "password": "echo2026"})
    c.cookies.clear()
    return {"X-Echo-Session": r.json()["token"]}


def ask(c, h, q):
    t = time.perf_counter()
    r = c.post("/api/ask", json={"question": q}, headers=h).json()
    return {"q": q, "ms": round((time.perf_counter() - t) * 1000), "answer": r.get("answer"),
            "insufficient": r.get("insufficient_evidence", r.get("insufficient")),
            "sources": [s.get("title") or s.get("filename") for s in r.get("citations", [])]}


with TestClient(app) as c:
    c.get("/api/meta")
    H = {u: login(c, u) for u in ("manager", "greenhaul", "founder", "kavitha", "paykirana")}
    ids = {}
    for f, title, date, vis, who in DOCS:
        with open(os.path.join(MAN, f), "rb") as fh:
            t = time.perf_counter()
            r = c.post("/api/documents", headers=H[who], files={"file": (f, fh)},
                       data={"title": title, "visibility": vis, "doc_date": date,
                             **({"startup": "GreenHaul"} if who == "greenhaul" or vis == "shared" else {})})
        assert r.status_code == 200, (f, r.text)
        ids[f[:3]] = r.json()["id"]
        out.setdefault("ingest_ms", {})[f[:3]] = round((time.perf_counter() - t) * 1000)
    M = H["manager"]

    def mems(doc):
        tl = c.get("/api/memory/timeline", headers=M).json()
        items = tl if isinstance(tl, list) else tl.get("items", tl.get("events", []))
        return [{"kind": m.get("kind"), "status": m.get("status"), "statement": m.get("statement"),
                 "confidence": m.get("confidence")} for m in items if m.get("document_id") == ids[doc]]

    # Q1 temporal contradiction
    out["q1"] = {"m01_units": mems("m01"), "m02_units": mems("m02"),
                 "review": [p for p in c.get("/api/review", headers=M).json() if "AP-2" in json.dumps(p) or "PostgreSQL" in json.dumps(p)][:3],
                 "ask": ask(c, M, "Where does GreenHaul store battery telemetry?"),
                 "replay": [(e["date"], e["type"], e["struck"], e["event"][:90]) for e in
                            c.get("/api/replay", params={"topic": "GreenHaul telemetry storage"}, headers=M).json()["data"]["events"]]}
    rv = [p for p in c.get("/api/review", headers=M).json() if p["kind"] == "supersede" and "TimescaleDB" in p["source"]["statement"]]
    out["q1"]["false_proposals"] = [(p["ref"], p["score"], p["source"]["statement"][:70], "->", p["target"]["statement"][:60])
                                    for p in c.get("/api/review", headers=M).json()
                                    if p["kind"] in ("supersede", "contradiction") and "GreenHaul" in json.dumps(p) and p not in rv]
    c.post(f"/api/review/{rv[0]['id']}/decide", json={"decision": "confirm"}, headers=M)
    out["q1"]["ask_after_confirm"] = ask(c, M, "Where does GreenHaul store battery telemetry?")
    out["q1"]["replay_after_confirm"] = [(e["date"], e["type"], e["struck"], e["event"][:70]) for e in
                                         c.get("/api/replay", params={"topic": "GreenHaul telemetry PostgreSQL TimescaleDB"}, headers=M).json()["data"]["events"]
                                         if "PostgreSQL" in e["event"] or "Timescale" in e["event"]]
    # Q2 banter
    out["q2"] = {"m03_units": mems("m03"),
                 "m03_claims": [(x["kind"], x["text"][:100], x.get("owner"), x.get("due_date")) for x in
                                c.get("/api/layer/claims", headers=M).json() if x["document_id"] == ids["m03"]]}
    # Q3 RBAC: founder of another startup, the GreenHaul founder and its mentor probe the private HR note
    probe = "Our van battery pack overheats when we fast-charge it at 45 degrees in the afternoon; we will add a fan."
    q3 = {}
    for u in ("founder", "greenhaul", "kavitha", "paykirana"):
        h = H[u]
        dump = json.dumps({
            "ask": c.post("/api/ask", json={"question": "Why did the van battery overheat during fast charging?"}, headers=h).json(),
            "radar": c.post("/api/radar", json={"text": probe, "session_id": "q3" + u, "paused": True}, headers=h).json(),
            "discover": c.post("/api/discover/check", json={"text": probe}, headers=h).json(),
            "search": c.get("/api/search", params={"q": "driver warning overheating"}, headers=h).json(),
            "claims": c.get("/api/layer/claims", headers=h).json(),
            "docs": c.get("/api/documents", headers=h).json()})
        q3[u] = {"leaked": ("written warning" in dump) or ("HR driver conduct" in dump) or (ids["m04"] in dump)}
    q3["manager_sees_it"] = ids["m04"] in json.dumps(c.get("/api/documents", headers=M).json())
    out["q3"] = q3
    # Q4 alert fatigue: routine drafts vs. one matching a past failure
    routine = ["Finished the invoice export for October and updated the driver rota for next week, nothing blocked.",
               "Reviewed two pull requests for the route planner UI today and merged the colour changes.",
               "Team lunch on Friday at one, please tell Leela if you cannot come so she can book a table.",
               "Uploading the October fuel and electricity receipts to the shared drive for the accountant to check.",
               "Reminder that the hub is closed on Monday for the festival, stand-up moves to Tuesday morning."]
    alerts = []
    for i, d in enumerate(routine):
        r = c.post("/api/radar", json={"text": d, "session_id": f"q4-{i}", "paused": True}, headers=M).json()
        alerts.append(len(r["items"]))
    fail = ("Our charging-slot booking tool double-books slots when two drivers book in the same minute; "
            "we are adding a retry when the booking fails.")
    t = time.perf_counter()
    hit = c.post("/api/radar", json={"text": fail, "session_id": "q4-fail"}, headers=M).json()
    ms = round((time.perf_counter() - t) * 1000)
    again = c.post("/api/radar", json={"text": fail, "session_id": "q4-fail"}, headers=M).json()
    out["q4"] = {"routine_alert_counts": alerts, "failure_draft_items": [(i.get("feature"), i["confidence"], i["claim"][:120]) for i in hit["items"]],
                 "radar_ms": ms, "second_call_items": len(again["items"]), "second_call_warnings": again["warnings"]}
    # Q5 implicit context
    out["q5"] = {"m06_units": mems("m06"),
                 "m06_claims": [(x["kind"], x["text"][:120]) for x in c.get("/api/layer/claims", headers=M).json() if x["document_id"] == ids["m06"]],
                 "ask": ask(c, M, "Did GreenHaul decide to lease or buy the new vans, and why?")}
    # Q6 purge
    before = {"units": len(mems("m07")),
              "claims": sum(1 for x in c.get("/api/layer/claims", headers=M).json() if x["document_id"] == ids["m07"]),
              "ask": ask(c, M, "How many e-vans will GreenHaul need in 2027?")}
    dele = c.delete(f"/api/documents/{ids['m07']}", headers=H["greenhaul"])
    from app import db  # noqa: E402
    left = {t.name: db.one(db.select(db.func.count()).select_from(t).where(t.c.document_id == ids["m07"]))
            for t in (db.chunks, db.memories, db.claims, db.entity_mentions) if "document_id" in t.c}
    after_ask = ask(c, M, "How many e-vans will GreenHaul need in 2027?")
    pii = "sample.person@example.invalid" in json.dumps(c.get("/api/search", params={"q": "survey contact phone email"}, headers=M).json())
    out["q6"] = {"before": before, "delete_status": dele.status_code, "rows_left_after_delete": left,
                 "after_ask": after_ask, "pii_searchable_after": pii}
    # Q7 cold start: what the 10 docs alone produced
    contra = c.get("/api/memory/contradictions", headers=M).json()
    out["q7"] = {"contradictions_touching_manual": [x for x in contra if any(v in json.dumps(x) for v in ids.values())][:5],
                 "busfactor": [(i["unit"], i["risk"], i["bus_factor"]) for i in
                               c.get("/api/busfactor", params={"q": "depot charging schedule"}, headers=M).json()["items"]][:3],
                 "m08_claims": [(x["kind"], x["text"][:100]) for x in c.get("/api/layer/claims", headers=M).json() if x["document_id"] == ids["m08"]]}
    # Q8 rename
    out["q8"] = {"ask_new_name": ask(c, M, "How did Fleet Charging v2 stop double-booking charging slots?"),
                 "ask_old_name": ask(c, M, "How did Project Voltline stop double-booking charging slots?"),
                 "ask_new_name_only": ask(c, M, "What problems has Fleet Charging v2 had?")}
    # Q9 unknowns
    out["q9"] = [ask(c, M, "What per-delivery price did GreenHaul agree with the quick-commerce partner?"),
                 ask(c, M, "Who approved GreenHaul's insurance provider for the vans?"),
                 ask(c, M, "What did the board decide about the hub's canteen menu?")]
    # Q10 latency
    out["q10"] = {"ingest_ms": out.pop("ingest_ms"), "ask_ms": [x["ms"] for x in [out["q1"]["ask"], *out["q9"]]],
                  "radar_ms": ms}
print(json.dumps(out, indent=1, default=str))
