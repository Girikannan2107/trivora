"""Audit tests: the ingestion orchestration end to end, rules R1–R6, knowledge evolution through human
approval, retrieval fallbacks, retries, MLflow names and upload safety. SAMPLE data only; every
document uploaded here carries a unique marker so reruns never collide."""

import io
import time
import uuid
import zipfile

import httpx
import pytest

from app import db, http_retry, rules, tracking
from conftest import PASSWORD

STEPS = ["validate", "parse", "translate", "chunk", "extract", "rules", "embed", "index", "link", "cemetery",
         "discover", "claims (F4)"]


def _tag() -> str:
    return uuid.uuid4().hex[:8]


def _upload(client, headers, text, title=None, startup="AgroSense", visibility="shared", date="2026-11-20"):
    body = {"title": title or f"Audit doc {_tag()}", "text": text, "visibility": visibility, "doc_date": date}
    if startup:
        body["startup"] = startup
    return client.post("/api/documents/text", headers=headers, json=body)


def _units(doc_id):
    return db.rows(db.select(db.memories).where(db.memories.c.document_id == doc_id))


def _open_proposal(kind, source_doc):
    ids = {m["id"] for m in _units(source_doc)}
    return next((p for p in db.rows(db.select(db.proposals).where(db.and_(
        db.proposals.c.kind == kind, db.proposals.c.state == "open"))) if p["source_id"] in ids), None)


# ---- demo logins are untouched -------------------------------------------------------

def test_demo_logins_still_work_with_their_original_password(client):
    for user in ("admin", "manager", "mentor", "founder", "paykirana"):
        r = client.post("/api/auth/login", json={"username": user, "password": PASSWORD})
        assert r.status_code == 200, (user, r.text)
    client.cookies.clear()


# ---- orchestration: every stage runs, in order, and reports its own status -------------

def test_upload_runs_every_stage_in_order_and_indexes_for_retrieval(client, manager):
    t = _tag()
    r = _upload(client, manager, f"Decision: we will pilot the Kestrel{t} soil probe on twelve farms in Erode. "
                                 "Why: the old probes corroded in saline soil.")
    assert r.status_code == 200 and r.json()["stage"] == "Ready", r.text
    doc = r.json()
    run = tracking.get_run(doc["run_id"])
    assert run["status"] == "FINISHED"
    assert [s["name"] for s in run["steps"]] == STEPS
    by = {s["name"]: s for s in run["steps"]}
    assert by["validate"]["status"] == "completed" and "bytes" in by["validate"]["detail"]
    assert by["translate"]["status"] == "skipped"  # English
    assert by["rules"]["counts"]["extracted"] >= 1 and by["rules"]["counts"]["stored"] >= 1
    assert by["embed"]["detail"].startswith("hashing-lexical:")  # no embedding API in tests: said plainly
    assert by["index"]["counts"]["units_new"] == by["rules"]["counts"]["stored"]
    assert run["metrics"]["units"] == by["rules"]["counts"]["stored"]
    # the next stage received the previous one's output: units point at stored chunks of this document
    chunk_ids = {c["id"] for c in db.rows(db.select(db.chunks.c.id).where(db.chunks.c.document_id == doc["id"]))}
    assert chunk_ids and all(u["chunk_id"] in chunk_ids for u in _units(doc["id"]))
    # retrieval finds it, from the indexed chunk, with a citation
    ans = client.post("/api/ask", headers=manager, json={"question": f"Which soil probe is Kestrel{t}?"}).json()
    assert any(c["document_id"] == doc["id"] for c in ans["citations"]), ans


def test_rules_endpoint_and_engines_report_r1_to_r6(client, admin, founder):
    assert [r["id"] for r in client.get("/api/rules", headers=founder).json()["rules"]] == \
        ["R1", "R2", "R3", "R4", "R5", "R6"]
    eng = client.get("/api/admin/engines", headers=admin).json()
    assert eng["rules"]["last"] and "R1 refused" in eng["rules"]["last"]["detail"]


# ---- R1–R4 on units ------------------------------------------------------------------------

DOC = {"id": "d1", "visibility": "shared", "startup": "AgroSense", "owner": "manager"}


def _u(statement, kind="decision", why="", confidence=0.8, valid_from="2026-10-01", chunk="c1"):
    return {"id": _tag(), "document_id": "d1", "chunk_id": chunk, "kind": kind, "statement": statement, "why": why,
            "who": "", "confidence": confidence, "valid_from": valid_from}


def test_r1_confidence_floor_and_verification(client):
    kept, rep = rules.apply_unit_rules(DOC, ["c1"], [
        _u("We will hire a field agronomist next quarter.", confidence=0.5),
        _u("We will open a second demo plot in Salem.", confidence=0.72),
        _u("We will buy two more drones for the survey.", confidence=0.9)], existing=[])
    assert rep["R1"]["refused"] == 1 and rep["R1"]["to_verify"] == 1 and len(kept) == 2
    assert rep["refused"][0]["rule"] == "R1"


def test_r2_provenance_and_dates(client, manager):
    kept, rep = rules.apply_unit_rules(DOC, ["c1"], [
        _u("We will move the sensor gateway to the barn roof.", chunk="other-doc-chunk"),
        _u("We will launch the farmer app in Kannada as well.", valid_from="2099-01-01"),
        _u("We will run the soil survey twice a year.", valid_from="Oct 2026")], existing=[])
    assert rep["R2"]["refused"] == 1 and rep["R2"]["dates_cleared"] == 2
    assert all(k["valid_from"] is None for k in kept) and all(k["who"] == "unknown" for k in kept)
    r = _upload(client, manager, f"Decision: we will test {_tag()} probes. Why: corrosion.", date="2099-01-01")
    assert r.status_code == 400 and r.json()["detail"].startswith("R2")


def test_r3_completeness(client):
    kept, rep = rules.apply_unit_rules(DOC, ["c1"], [
        _u("TBD"), _u("We will switch to drip irrigation kits.", why="n/a"),
        _u("We will price the kit at INR 4,000 per farm.")], existing=[])
    assert rep["R3"]["refused"] == 1 and rep["R3"]["reasons_cleared"] == 1
    assert rep["R3"]["decisions_without_reason"] == 2 and len(kept) == 2 and kept[0]["why"] == ""


def test_r4_duplicates_in_document_and_same_audience_only(client, manager):
    kept, rep = rules.apply_unit_rules(DOC, ["c1"], [
        _u("We will use LoRa gateways for the farm sensors."),
        _u("We will use LoRa gateways for the farm sensors!")], existing=[])
    assert rep["R4"]["refused_in_document"] == 1 and len(kept) == 1
    t = _tag()
    text = f"Decision: we will store the Wren{t} sensor readings in a cloud time-series database. Why: retention."
    first = _upload(client, manager, text, visibility="shared").json()
    again = _upload(client, manager, text + " ", visibility="shared").json()  # new bytes, same knowledge
    assert len(_units(first["id"])) >= 1 and len(_units(again["id"])) == 0
    steps = {s["name"]: s for s in tracking.get_run(again["run_id"])["steps"]}
    assert steps["rules"]["counts"]["R4.refused_existing"] >= 1
    # a document with another audience never suppresses a unit (that would reveal a hidden document)
    other = _upload(client, manager, text + "  ", visibility="programme").json()
    assert len(_units(other["id"])) >= 1


# ---- R5 / R6 and human approval -------------------------------------------------------------

def _supersede_pair(client, manager):
    t = _tag()
    old = _upload(client, manager, f"Decision: we will use Heron{t} gateways from Semtech for the farm sensors. "
                                   "Why: range.", date="2026-09-01").json()
    new = _upload(client, manager, f"Decision: we are switching from Heron{t} gateways from Semtech to a Wirepas "
                                   "mesh instead. Why: coverage.", date="2026-10-01").json()
    p = _open_proposal("supersede", new["id"])
    assert p, "a supersede proposal was expected"
    return old, new, p


def test_approval_applies_only_after_a_person_confirms(client, manager):
    old, new, p = _supersede_pair(client, manager)
    older = db.one(db.select(db.memories).where(db.memories.c.id == p["target_id"]))
    assert older["status"] == "active"  # proposed, not applied
    client.post(f"/api/review/{p['id']}/decide", headers=manager, json={"decision": "reject"})
    assert db.one(db.select(db.memories).where(db.memories.c.id == p["target_id"]))["status"] == "active"
    client.post(f"/api/review/{p['id']}/undo", headers=manager)
    r = client.post(f"/api/review/{p['id']}/decide", headers=manager, json={"decision": "confirm"})
    assert r.status_code == 200
    older = db.one(db.select(db.memories).where(db.memories.c.id == p["target_id"]))
    assert older["status"] == "superseded" and older["invalid_at"]
    audit = db.rows(db.select(db.audit).where(db.audit.c.object.like(f"%{p['ref']}%")))
    assert {a["action"] for a in audit} >= {"review.reject", "review.undo", "review.confirm"}


def test_r6_reprocess_keeps_confirmed_links(client, manager):
    old, new, p = _supersede_pair(client, manager)
    assert client.post(f"/api/review/{p['id']}/decide", headers=manager, json={"decision": "confirm"}).status_code == 200
    r = client.post(f"/api/documents/{new['id']}/reprocess", headers=manager)
    assert r.status_code == 200
    assert db.one(db.select(db.memories).where(db.memories.c.id == p["source_id"]))  # same unit id kept
    assert db.one(db.select(db.memories).where(db.memories.c.id == p["target_id"]))["status"] == "superseded"
    assert db.rows(db.select(db.edges).where(db.edges.c.proposal_id == p["id"]))
    steps = {s["name"]: s for s in tracking.get_run(r.json()["run_id"])["steps"]}
    assert steps["index"]["counts"]["units_kept"] >= 1 and steps["index"]["counts"]["units_retired"] == 0


def test_r6_deleting_a_document_restores_what_its_links_changed(client, manager):
    old, new, p = _supersede_pair(client, manager)
    client.post(f"/api/review/{p['id']}/decide", headers=manager, json={"decision": "confirm"})
    assert client.delete(f"/api/documents/{new['id']}", headers=manager).status_code in (200, 204)
    older = db.one(db.select(db.memories).where(db.memories.c.id == p["target_id"]))
    assert older["status"] == "active" and older["invalid_at"] is None
    assert db.one(db.select(db.proposals).where(db.proposals.c.id == p["id"]))["state"] == "closed"
    assert not db.rows(db.select(db.edges).where(db.edges.c.proposal_id == p["id"]))
    assert db.rows(db.select(db.audit).where(db.audit.c.action == "memory.link_closed"))
    r = client.post(f"/api/review/{p['id']}/undo", headers=manager)
    assert r.status_code == 409 and "R6" in r.json()["detail"]


def test_r5_refuses_to_supersede_an_already_superseded_unit(client, manager):
    old, new, p = _supersede_pair(client, manager)
    client.post(f"/api/review/{p['id']}/decide", headers=manager, json={"decision": "confirm"})
    other = db.insert_row(db.proposals, {"id": db.new_id(), "ref": f"T-{_tag()}", "kind": "supersede",
                                         "source_id": p["source_id"], "target_id": p["target_id"], "payload": {},
                                         "reasoning": "test", "score": 0.5, "engine": "test", "state": "open",
                                         "created_at": db.iso(), "run_id": None})
    r = client.post(f"/api/review/{other['id']}/decide", headers=manager, json={"decision": "confirm"})
    assert r.status_code == 409 and r.json()["detail"].startswith("R5")
    assert db.one(db.select(db.proposals).where(db.proposals.c.id == other["id"]))["state"] == "open"


def test_r5_link_checks():
    a = {"id": "a", "kind": "decision", "status": "active", "valid_from": "2026-10-01"}
    b = {"id": "b", "kind": "decision", "status": "active", "valid_from": "2026-09-01"}
    assert rules.check_link("supersede", a, b) is None
    assert "itself" in rules.check_link("supersede", a, a)
    assert "before" in rules.check_link("supersede", b, a)
    assert "cannot join" in rules.check_link("supersede", {**a, "kind": "issue"}, b)
    assert "no longer exists" in rules.check_link("supersede", a, None)
    assert "already superseded" in rules.check_link("supersede", a, {**b, "status": "superseded"}, at_confirm=True)


def test_references_stay_unique_after_deletes(client, manager):
    before = {p["ref"] for p in db.rows(db.select(db.proposals.c.ref))}
    old, new, p = _supersede_pair(client, manager)
    client.delete(f"/api/documents/{new['id']}", headers=manager)  # removes the newest open proposal
    old2, new2, p2 = _supersede_pair(client, manager)
    refs = [r["ref"] for r in db.rows(db.select(db.proposals.c.ref))]
    assert len(refs) == len(set(refs)) and p2["ref"] not in before


# ---- retrieval fallbacks ---------------------------------------------------------------------

def test_one_stale_vector_no_longer_disables_dense_retrieval(client, manager):
    from app import access, retrieval

    c = db.one(db.select(db.chunks).limit(1))
    db.execute(db.update(db.chunks).where(db.chunks.c.id == c["id"]).values(embed_signature="other:model:3"))
    retrieval.invalidate()
    try:
        res = retrieval.search(access.SYSTEM, "LoRa gateway night data gaps")
        assert res.mode == "hybrid: keyword + vector + graph"
        assert retrieval.build_index(access.SYSTEM).vector_chunks == len(retrieval.build_index(access.SYSTEM).rows) - 1
    finally:
        db.execute(db.update(db.chunks).where(db.chunks.c.id == c["id"]).values(embed_signature=c["embed_signature"]))
        retrieval.invalidate()


def test_query_embedding_failure_is_reported_not_hidden(client, monkeypatch):
    from app import access, retrieval
    from app.embeddings import Embedder, EmbeddingUnavailable

    def boom(self, text, query=False):
        raise EmbeddingUnavailable("test outage")

    monkeypatch.setattr(Embedder, "embed_one", boom)
    res = retrieval.search(access.SYSTEM, "LoRa gateway night data gaps")
    assert res.hits and "keyword + graph" in res.mode and "test outage" in res.mode
    base = retrieval.search(access.SYSTEM, "LoRa gateway", baseline=True)
    assert "unavailable" in base.mode


def test_translation_failure_is_recorded_as_fallback(client, manager, monkeypatch):
    from app import pipeline
    from app.translator import TranslationResult

    monkeypatch.setattr(pipeline, "translate_to_english",
                        lambda text, enabled=True, declared=None: TranslationResult(
                            "ta", text, "failed", "Detected: Tamil. Translator failed (ConnectError); original text kept."))
    r = _upload(client, manager, f"Decision: we will test {_tag()} moisture probes in Theni. Why: drought.")
    st = {s["name"]: s for s in tracking.get_run(r.json()["run_id"])["steps"]}["translate"]
    assert st["status"] == "fallback" and "original text kept" in st["detail"]


# ---- retries, MLflow names, upload safety, indexes -------------------------------------------

def test_retry_on_temporary_errors_only(monkeypatch):
    monkeypatch.setattr(http_retry, "DELAYS", (0.0, 0.0))
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503 if len(calls) < 3 else 200, json={"ok": True})

    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        assert http_retry.post(c, "https://x.test/a").status_code == 200 and len(calls) == 3
    calls.clear()
    with httpx.Client(transport=httpx.MockTransport(lambda r: (calls.append(1), httpx.Response(400))[1])) as c:
        with pytest.raises(httpx.HTTPStatusError):
            http_retry.post(c, "https://x.test/a")
    assert len(calls) == 1


def test_mlflow_names_are_made_valid():
    assert tracking.mlflow_key("step_ms.claims (F4)") == "step_ms.claims _F4_"
    assert tracking.mlflow_key("step_ms.judge · issue · manager") == "step_ms.judge _ issue _ manager"
    assert tracking.mlflow_key("step_ms.parse") == "step_ms.parse"


def test_mlflow_unreachable_never_breaks_ingestion(client, manager, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "MLFLOW_TRACKING_URI", "http://127.0.0.1:9")
    monkeypatch.setitem(tracking._mirror_backoff, "until", 0.0)
    r = _upload(client, manager, f"Decision: we will log {_tag()} rainfall daily. Why: irrigation planning.")
    assert r.status_code == 200 and r.json()["stage"] == "Ready"
    for _ in range(40):
        st = tracking.get_run(r.json()["run_id"])["mlflow_status"]
        if st not in ("queued", ""):
            break
        time.sleep(0.25)
    assert st.startswith("mirror failed") or st.startswith("skipped")


def test_zip_bomb_docx_is_refused(client, manager):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (60 * 1024 * 1024))
    r = client.post("/api/documents", headers=manager, files={"file": ("big.docx", buf.getvalue())},
                    data={"visibility": "programme"})
    assert r.status_code == 422 and "unpacked" in r.json()["detail"]


def test_pdf_with_too_many_pages_is_refused(client, manager):
    from pypdf import PdfWriter

    from app import parsing

    w = PdfWriter()
    for _ in range(parsing.MAX_PDF_PAGES + 1):
        w.add_blank_page(width=72, height=72)
    buf = io.BytesIO()
    w.write(buf)
    r = client.post("/api/documents", headers=manager, files={"file": ("long.pdf", buf.getvalue())},
                    data={"visibility": "programme"})
    assert r.status_code == 422 and "limit is" in r.json()["detail"]


def test_extra_indexes_exist(client):
    from sqlalchemy import inspect

    insp = inspect(db.get_engine())
    names = {i["name"] for t in ("proposals", "edges", "memories", "runs") for i in insp.get_indexes(t)}
    assert {n for n, _, _ in db.EXTRA_INDEXES} <= names
