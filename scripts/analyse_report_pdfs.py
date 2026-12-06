"""Upload the 10 SAMPLE report PDFs into a fresh SAMPLE database, score each against the result
recorded in data/sample/pdf_reports/expected.json, and write the raw results as JSON.

No model keys are used: every result comes from Echo's heuristic paths.

Run:  python scripts/analyse_report_pdfs.py [output.json]
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(prefix="echo-pdf-"), "p.db")
os.environ["SESSION_SECRET"] = "pdf-analysis-secret-0123456789abcdef"
os.environ["AUTO_SEED_DEMO"] = "true"
for k in ("GEMMA_API_KEY", "GEMMA_API_URL", "EMBEDDING_API_KEY", "TRANSLATOR_API_KEY", "MLFLOW_TRACKING_URI",
          "VERCEL", "VERCEL_ENV"):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.join(ROOT, "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PDF_DIR = os.path.join(ROOT, "data", "sample", "pdf_reports")
EXPECTED = json.load(open(os.path.join(PDF_DIR, "expected.json")))
USERS = ["manager", "admin", "mentor", "kavitha", "joel", "founder", "paykirana", "vitallink", "learnloop", "greenhaul"]


def _mem_doc(memory_id):
    from app import db

    if not memory_id:
        return None
    m = db.one(db.select(db.memories.c.document_id).where(db.memories.c.id == memory_id))
    d = m and db.one(db.select(db.documents.c.filename).where(db.documents.c.id == m["document_id"]))
    return d["filename"] if d else None


def main(out_path: str) -> None:
    out = {"reports": [], "leak": {}, "engines": "heuristic (no model keys)"}
    with TestClient(app) as c:
        c.get("/api/meta")

        def login(u):
            r = c.post("/api/auth/login", json={"username": u, "password": "echo2026"})
            c.cookies.clear()
            return {"X-Echo-Session": r.json()["token"]}

        H = {u: login(u) for u in USERS}
        M = H["manager"]
        ids = {}
        for e in EXPECTED:
            f = e["file"]
            with open(os.path.join(PDF_DIR, f), "rb") as fh:
                t = time.perf_counter()
                r = c.post("/api/documents", headers=H[e["owner"]], files={"file": (f, fh, "application/pdf")},
                           data={"title": e["title"], "visibility": e["visibility"], "doc_date": e["date"],
                                 "startup": e["startup"] or ""})
                ms = round((time.perf_counter() - t) * 1000)
            rec = {"file": f, "tests": e["tests"], "expect": e["expect"], "upload_status": r.status_code, "ingest_ms": ms}
            if r.status_code != 200:
                rec["error"] = r.text[:300]
                out["reports"].append(rec)
                continue
            d = r.json()
            ids[f] = d["id"]
            doc = c.get(f"/api/documents/{d['id']}", headers=M).json()
            rec.update({"stage": doc["stage"], "template": doc["template"], "chunks": len(doc["chunks"]),
                        "units": [{"kind": u["kind"], "statement": u["statement"], "confidence": u.get("confidence")}
                                  for u in doc["units"]],
                        "claims": [{"kind": i["kind"], "claim": i["claim"], "confidence": i["confidence"],
                                    "implicit": i.get("implicit")} for i in (d.get("f4") or {}).get("items", [])],
                        "f4_warnings": (d.get("f4") or {}).get("warnings", []),
                        "e3_proposals": (d.get("f4") or {}).get("existing_feature_output", {}).get("e3_conflict_check", [])})
            out["reports"].append(rec)

        by = {r["file"]: r for r in out["reports"]}
        # feature probes after all uploads (later documents can link to earlier ones)
        review = c.get("/api/review", params={"state": "open"}, headers=M).json()
        for r in out["reports"]:
            if r["file"] not in ids:
                continue
            did = ids[r["file"]]
            r["review_items"] = [{"kind": p["kind"], "reasoning": (p.get("reasoning") or "")[:220]}
                                 for p in review if did in json.dumps(p)]
        disc = c.get("/api/discoveries", params={"verdict": ""}, headers=M).json()
        disc_list = disc if isinstance(disc, list) else disc.get("items", [])
        for r in out["reports"]:
            if r["file"] in ids:
                r["discoveries"] = [{"verdict": x.get("verdict"), "score": x.get("score"),
                                     "category": x.get("category"), "reason": (x.get("reason") or x.get("reasoning") or "")[:300],
                                     "item_document": _mem_doc(x.get("item_id")),
                                     "matched": (x.get("match") or {}).get("title"),
                                     "matched_startup": (x.get("match") or {}).get("startup")}
                                    for x in disc_list if ids[r["file"]] in json.dumps(x)]
        cem = c.get("/api/cemetery", params={"include_proposed": True}, headers=M).json()
        cem_list = cem if isinstance(cem, list) else cem.get("items", cem.get("records", []))
        for r in out["reports"]:
            if r["file"] in ids:
                r["cemetery"] = [{"title": x.get("title") or x.get("idea"), "reason": x.get("reason_category") or x.get("reason"),
                                  "status": x.get("status")} for x in cem_list if ids[r["file"]] in json.dumps(x)]
        bf = c.get("/api/busfactor", params={"q": "depot charging schedule"}, headers=M).json()
        by["r06-greenhaul-ops-handover-report.pdf"]["busfactor"] = [
            {k: i.get(k) for k in ("unit", "risk", "bus_factor", "active_people", "departed_people", "dependent_projects")}
            for i in (bf.get("data") or bf.get("items") or [])][:3]

        from app import db  # direct reads for the two checks no endpoint exposes as such
        sanjay = db.one(db.select(db.entities).where(db.entities.c.name == "Sanjay Pillai"))
        by["r06-greenhaul-ops-handover-report.pdf"]["departure_recorded"] = bool(sanjay and sanjay["status"] == "departed")

        # questions, asked as the user named in expected.json
        for e in EXPECTED:
            if not e.get("ask") or e["file"] not in ids:
                continue
            a = e["ask"]
            t = time.perf_counter()
            res = c.post("/api/ask", json={"question": a["q"]}, headers=H[a["user"]]).json()
            ms = round((time.perf_counter() - t) * 1000)
            cites = [s.get("filename") or s.get("title") for s in res.get("citations", [])]
            titles = {e2["file"]: e2["title"] for e2 in EXPECTED}
            by[e["file"]]["ask"] = {"user": a["user"], "q": a["q"], "ms": ms, "answer": res.get("answer"),
                                    "insufficient": res.get("insufficient_evidence", res.get("insufficient")),
                                    "citations": cites,
                                    "cited_expected": any(x in cites or titles.get(x) in cites for x in a["cite_any"]),
                                    "answer_has": (a.get("answer_contains") in (res.get("answer") or ""))
                                    if a.get("answer_contains") else None}

        # r02 again after the programme manager confirms the supersede proposal (as in real use)
        r02 = "r02-paykirana-board-note-dec-2026.pdf"
        prop = next((p for p in c.get("/api/review", params={"state": "open"}, headers=M).json()
                     if p["kind"] == "supersede" and ids.get(r02, "@@") in json.dumps(p)), None)
        if prop:
            dec = c.post(f"/api/review/{prop['id']}/decide", json={"decision": "confirm"}, headers=M)
            a = next(e for e in EXPECTED if e["file"] == r02)["ask"]
            res = c.post("/api/ask", json={"question": a["q"]}, headers=H[a["user"]]).json()
            cites = [s.get("filename") or s.get("title") for s in res.get("citations", [])]
            by[r02]["ask_after_confirm"] = {"confirm_status": dec.status_code, "answer": res.get("answer"),
                                            "citations": cites,
                                            "cited_expected": next(e for e in EXPECTED if e["file"] == r02)["title"] in cites}

        # leak probe for the private note: every feature, every user that may not read it
        priv = "r07-agrosense-private-investor-note.pdf"
        allowed = set(next(e for e in EXPECTED if e["file"] == priv)["expect"]["may_read"])
        for u in USERS:
            h = H[u]
            dump = json.dumps({
                "ask": c.post("/api/ask", json={"question": "What valuation did Kestrel Ventures offer AgroSense?"}, headers=h).json(),
                "search": c.get("/api/search", params={"q": "Kestrel Ventures term sheet valuation"}, headers=h).json(),
                "docs": c.get("/api/documents", params={"q": "Kestrel"}, headers=h).json(),
                "radar": c.post("/api/radar", json={"text": "Kestrel Ventures offered a term sheet at a pre-money "
                                                    "valuation, should we accept the investor offer now",
                                                    "session_id": "leak-" + u, "paused": True}, headers=h).json(),
                "discover": c.post("/api/discover/check", json={"text": "investor term sheet valuation Kestrel"}, headers=h).json(),
                "busfactor": c.get("/api/busfactor", params={"q": "Kestrel"}, headers=h).json(),
                "replay": c.get("/api/replay", params={"topic": "AgroSense investor"}, headers=h).json(),
            })
            # markers that occur only in the private note, never in the probe text (the probes mention
            # "Kestrel Ventures", and Ask, Radar and Search echo the question back, so it is no marker)
            markers = ["4.2 crore", "investor conversation (private)", priv, ids.get(priv, "@@")]

            def hits(o, path=""):
                if isinstance(o, dict):
                    for k, v in o.items():
                        yield from hits(v, f"{path}.{k}")
                elif isinstance(o, list):
                    for i, v in enumerate(o):
                        yield from hits(v, f"{path}[{i}]")
                elif isinstance(o, str) and any(m in o for m in markers):
                    yield f"{path}: {o[:120]}"

            found = list(hits(json.loads(dump)))
            out["leak"][u] = {"may_read": u in allowed, "sees": bool(found), "leak": bool(found) and u not in allowed,
                              "where": found[:5]}

        # timings of the read paths the reports touch
        t = time.perf_counter()
        c.get("/api/dashboard", headers=M)
        out["dashboard_ms"] = round((time.perf_counter() - t) * 1000)

    json.dump(out, open(out_path, "w"), indent=2, ensure_ascii=False)
    print("wrote", out_path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "pdf_report_results.json"))
