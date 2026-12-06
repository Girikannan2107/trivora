"""Wiki, FAQ base, processing queue, chat fork/rewind, experiments, and the 22-language detector."""

import pytest

from app import translator
from app.translator import detect_language, translate_to_english

from conftest import login

PRIVATE_TEXT = ("SAMPLE. Board note for AgroSense, private.\nPresent: Zubin Qadri, Leela Menon\n"
                "Decision: Zubin Qadri will lead the Quillmark pilot from 1 March 2027 because the "
                "Quillmark grant needs a named lead. Risk: the Quillmark grant may lapse in April.")


@pytest.fixture(scope="module")
def private_doc(client, founder):
    r = client.post("/api/documents/text", headers=founder,
                    json={"title": "SAMPLE AgroSense private board note", "text": PRIVATE_TEXT,
                          "visibility": "private", "startup": "AgroSense"})
    assert r.status_code == 200, r.text
    yield r.json()
    client.delete(f"/api/documents/{r.json()['id']}", headers=founder)


def _page_ids(client, h, q=""):
    w = client.get("/api/wiki", params={"q": q}, headers=h).json()
    return {p["name"]: p["id"] for g in w["groups"] for p in g["pages"]}


# ---- wiki ---------------------------------------------------------------------------------------------

def test_wiki_pages_come_from_visible_documents_only(client, founder, manager, private_doc):
    mine = _page_ids(client, founder, "Zubin")
    assert "Zubin Qadri" in mine
    page = client.get(f"/api/wiki/{mine['Zubin Qadri']}", headers=founder).json()
    assert page["documents"][0]["id"] == private_doc["id"]
    assert "named in 1 document" in page["summary"]
    other = login(client, "vitallink")
    assert "Zubin Qadri" not in _page_ids(client, other, "Zubin")
    assert client.get(f"/api/wiki/{mine['Zubin Qadri']}", headers=other).status_code == 404
    mentor = login(client, "mentor")
    assert client.get(f"/api/wiki/{mine['Zubin Qadri']}", headers=mentor).status_code == 404
    assert "Zubin Qadri" in _page_ids(client, manager, "Zubin")


def test_wiki_skips_header_words(client, manager):
    names = set(_page_ids(client, manager))
    assert not names & {"Date", "From", "To", "Subject"}


def test_wiki_page_sections_cite_their_documents(client, manager):
    pages = _page_ids(client, manager)
    team = next(i for n, i in pages.items() if n == "PayKirana")
    p = client.get(f"/api/wiki/{team}", headers=manager).json()
    assert p["type"] == "team" and p["sections"], p
    for s in p["sections"]:
        for it in s["items"]:
            assert it["document_id"] and it["filename"]


def test_wiki_notes_revisions_rollback_and_visibility(client, manager, founder):
    pages = _page_ids(client, manager)
    eid = pages["PayKirana"]
    assert client.put(f"/api/wiki/{eid}/note", headers=founder, json={"body": "x"}).status_code == 403
    v1 = client.put(f"/api/wiki/{eid}/note", headers=manager,
                    json={"body": "SAMPLE note v1, for everyone.", "visibility": "programme"}).json()
    v2 = client.put(f"/api/wiki/{eid}/note", headers=manager,
                    json={"body": "SAMPLE note v2, managers only.", "visibility": "private"}).json()
    assert (v1["version"], v2["version"]) == (v1["version"], v1["version"] + 1)
    # the newest revision is private: a founder sees no note at all (not an older one)
    other = login(client, "vitallink")
    assert client.get(f"/api/wiki/{eid}", headers=other).json()["note"] is None
    assert client.get(f"/api/wiki/{eid}", headers=manager).json()["note"]["body"].endswith("managers only.")
    r = client.post(f"/api/wiki/{eid}/rollback", headers=manager, json={"version": v1["version"]}).json()
    assert r["version"] == v2["version"] + 1 and r["note"] == f"rollback to v{v1['version']}"
    assert client.get(f"/api/wiki/{eid}", headers=other).json()["note"]["body"] == "SAMPLE note v1, for everyone."
    revs = client.get(f"/api/wiki/{eid}/revisions", headers=manager).json()
    assert [x["version"] for x in revs][:3] == [r["version"], v2["version"], v1["version"]]


def test_wiki_note_is_never_wider_than_its_source(client, manager, private_doc):
    eid = _page_ids(client, manager, "Zubin")["Zubin Qadri"]
    row = client.put(f"/api/wiki/{eid}/note", headers=manager,
                     json={"body": "SAMPLE: leads the pilot.", "visibility": "programme",
                           "sources": [private_doc["id"]]}).json()
    assert row["visibility"] == "private"


# ---- FAQ -------------------------------------------------------------------------------------------------

def test_faq_crud_and_ask_match(client, manager, founder):
    assert client.post("/api/faqs", headers=founder, json={"question": "How?", "answer": "x"}).status_code in (403, 422)
    f = client.post("/api/faqs", headers=manager, json={
        "question": "How do I book the incubation hub demo room?",
        "answer": "SAMPLE: book it on the hub calendar two days ahead.", "visibility": "programme",
        "tags": ["facilities"]}).json()
    assert f["visibility"] == "programme"
    assert any(x["id"] == f["id"] for x in client.get("/api/faqs", params={"q": "demo room"}, headers=founder).json())
    res = client.post("/api/ask", headers=founder, json={"question": "How can I book the hub demo room?"}).json()
    assert res["faq"] and res["faq"][0]["id"] == f["id"]
    upd = client.put(f"/api/faqs/{f['id']}", headers=manager, json={
        "question": f["question"], "answer": "SAMPLE: three days ahead.", "visibility": "programme"}).json()
    assert upd["answer"] == "SAMPLE: three days ahead."
    assert client.delete(f"/api/faqs/{f['id']}", headers=manager).status_code == 200
    assert client.get("/api/faqs", params={"q": "demo room"}, headers=founder).json() == []


def test_faq_from_a_private_source_stays_private(client, manager, founder, private_doc):
    f = client.post("/api/faqs", headers=manager, json={
        "question": "Who leads the Quillmark pilot at AgroSense?", "answer": "SAMPLE: Zubin Qadri.",
        "visibility": "programme", "sources": [private_doc["id"]]}).json()
    assert f["visibility"] == "private"
    for u in ("vitallink", "mentor", "paykirana"):
        h = login(client, u)
        assert client.get("/api/faqs", headers=h).json() == [] or all(x["id"] != f["id"] for x in client.get("/api/faqs", headers=h).json())
        res = client.post("/api/ask", headers=h, json={"question": "Who leads the Quillmark pilot at AgroSense?"}).json()
        assert all(x["id"] != f["id"] for x in res["faq"])
        assert "Zubin" not in str(res)
    client.delete(f"/api/faqs/{f['id']}", headers=manager)


def test_faq_from_two_teams_shared_sources_becomes_private(client, manager):
    from app import db

    shared = db.rows(db.select(db.documents.c.id, db.documents.c.startup)
                     .where(db.documents.c.visibility == "shared").where(db.documents.c.startup.isnot(None)))
    a = next(d for d in shared if d["startup"] == "PayKirana")
    b = next(d for d in shared if d["startup"] == "AgroSense")
    f = client.post("/api/faqs", headers=manager, json={"question": "SAMPLE: what did both teams decide?",
                                                         "answer": "SAMPLE.", "visibility": "shared",
                                                         "sources": [a["id"], b["id"]]}).json()
    assert (f["visibility"], f["startup"]) == ("private", None)
    one = client.post("/api/faqs", headers=manager, json={"question": "SAMPLE: what did PayKirana decide?",
                                                           "answer": "SAMPLE.", "visibility": "programme",
                                                           "sources": [a["id"]]}).json()
    assert (one["visibility"], one["startup"]) == ("shared", "PayKirana")
    for x in (f, one):
        client.delete(f"/api/faqs/{x['id']}", headers=manager)


# ---- processing queue and timeline -----------------------------------------------------------------------

def test_task_queue_and_document_timeline(client, manager, founder, private_doc):
    assert client.get("/api/tasks", headers=founder).status_code == 403
    q = client.get("/api/tasks", headers=manager).json()
    assert set(q["counts"]) >= {"Queued", "Processing", "Ready", "Failed"} and q["counts"]["Ready"] >= 29
    t = client.get(f"/api/documents/{private_doc['id']}/timeline", headers=founder).json()
    names = [s["name"] for s in t["steps"]]
    assert names[:4] == ["validate", "parse", "translate", "chunk"] and t["run"]["status"] == "FINISHED"
    assert client.get(f"/api/documents/{private_doc['id']}/timeline", headers=login(client, "vitallink")).status_code == 404


def test_task_queue_flags_stuck_documents(client, manager):
    from app import db

    d = db.one(db.select(db.documents).where(db.documents.c.stage == "Ready").limit(1))
    db.execute(db.update(db.documents).where(db.documents.c.id == d["id"]).values(stage="Processing"))
    db.execute(db.update(db.runs).where(db.runs.c.id == d["run_id"]).values(started_at="2026-01-01T00:00:00+00:00"))
    try:
        q = client.get("/api/tasks", headers=manager).json()
        item = next(i for i in q["items"] if i["id"] == d["id"])
        assert item["stuck"] and q["stuck"] >= 1
        assert client.post(f"/api/documents/{d['id']}/reprocess", headers=manager).status_code == 200
        assert all(i["id"] != d["id"] for i in client.get("/api/tasks", headers=manager).json()["items"])
    finally:
        db.execute(db.update(db.documents).where(db.documents.c.id == d["id"]).values(stage="Ready"))


# ---- chat fork / rewind ------------------------------------------------------------------------------------

def test_fork_and_rewind_a_conversation(client, founder):
    a = client.post("/api/ask", headers=founder, json={"question": "Why did PayKirana switch away from Northbank?"}).json()
    client.post("/api/ask", headers=founder, json={"question": "What happened next?", "conversation_id": a["conversation_id"]})
    conv = client.get(f"/api/conversations/{a['conversation_id']}", headers=founder).json()
    assert len(conv["messages"]) == 4
    first_answer = conv["messages"][1]["id"]
    f = client.post(f"/api/conversations/{a['conversation_id']}/fork", headers=founder,
                    json={"message_id": first_answer}).json()
    assert f["copied"] == 2
    fork = client.get(f"/api/conversations/{f['conversation_id']}", headers=founder).json()
    assert [m["role"] for m in fork["messages"]] == ["user", "assistant"] and fork["title"].endswith("(fork)")
    # rewind: drop the second question and ask a different one in the fork
    second_q = conv["messages"][2]["id"]
    r = client.post(f"/api/conversations/{a['conversation_id']}/fork", headers=founder,
                    json={"message_id": second_q, "include": False}).json()
    assert r["copied"] == 2
    client.post("/api/ask", headers=founder, json={"question": "Who decided it?", "conversation_id": r["conversation_id"]})
    assert len(client.get(f"/api/conversations/{r['conversation_id']}", headers=founder).json()["messages"]) == 4
    lin = client.get(f"/api/conversations/{a['conversation_id']}/lineage", headers=founder).json()
    assert set(lin["forks"]) == {f["conversation_id"], r["conversation_id"]}
    assert client.get(f"/api/conversations/{r['conversation_id']}/lineage", headers=founder).json()["parent_id"] == a["conversation_id"]
    # someone else cannot fork it
    assert client.post(f"/api/conversations/{a['conversation_id']}/fork", headers=login(client, "mentor"),
                       json={"message_id": first_answer}).status_code == 404


# ---- experiments ---------------------------------------------------------------------------------------------

def test_experiments_series_compare_and_mirror_status(client, admin, manager):
    assert client.get("/api/admin/experiments", headers=manager).status_code == 403
    e = client.get("/api/admin/experiments", headers=admin).json()
    ing = next(x for x in e["experiments"] if x["name"] == "ingestion")
    assert ing["runs"] >= 29 and "chunks" in ing["metric_keys"]
    s = client.get("/api/admin/experiments/ingestion/series", params={"metric": "chunks"}, headers=admin).json()
    assert len(s) >= 29 and all(isinstance(p["value"], float) for p in s)
    assert s == sorted(s, key=lambda p: p["at"])
    ids = [p["run_id"] for p in s[:3]]
    c = client.get("/api/admin/compare", params={"ids": ",".join(ids)}, headers=admin).json()
    assert [r["id"] for r in c["runs"]] == ids
    assert any(p["key"] == "filename" and p["differs"] for p in c["params"])
    assert any(m["key"] == "chunks" and len(m["values"]) == 3 for m in c["metrics"])
    t = client.post("/api/admin/mlflow/test", headers=admin).json()
    assert t["state"] == "local" and t["configured"] is False and t["auth"] == "none"


def test_mirror_status_never_shows_secrets(monkeypatch):
    from app import hub
    from app.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "MLFLOW_TRACKING_URI", "https://user:pw@dagshub.com/acme/echo.mlflow")
    monkeypatch.setattr(s, "MLFLOW_TRACKING_TOKEN", "tok-secret")
    m = hub.mirror_status()
    assert m["host"] == "dagshub.com" and m["kind"] == "DagsHub" and m["auth"] == "token"
    assert "tok-secret" not in str(m) and "pw" not in str(m)


# ---- 22 languages ---------------------------------------------------------------------------------------------

SAMPLES = {
    "hi": "हमने यह फैसला किया है कि नया बैंक बेहतर है और हम अगले महीने से इसका उपयोग करेंगे।",
    "mr": "आम्ही नवीन बँक निवडली आहे आणि पुढील महिन्यापासून ती वापरणार आहोत, त्यामुळे खर्च कमी झाले.",
    "ne": "हामी नयाँ बैंक प्रयोग गर्न तयार छौं र यो निर्णय गरेको छ, पनि खर्च कम हुन्छ।",
    "sa": "वयम् नूतनं वित्तकोशं स्वीकुर्मः इति निर्णयः कृतम् अस्ति, सः अपि उत्तमः एव भवति।",
    "kok": "आमी नवी बँक वापरपाक थारायलां आनी हें काम फुडल्या म्हयन्यांत जालें, हांव खोशी आसा.",
    "mai": "हम नव बैंक चुनलहुँ अछि आ ई निर्णय सेहो नीक छल, अहाँ कें कहलहुँ।",
    "doi": "असें नमें बैंक कन्नै कम्म करने दा फैसला कीता ऐ, ते एह् फैसला ठीक ऐ।",
    "brx": "आं गोदान बेंकखौ बाहायनो थाखाय सोरखार लानाय जायो आरो बेयो मोन जायो।",
    "bn": "আমরা নতুন ব্যাংক বেছে নিয়েছি এবং আগামী মাস থেকে এটি ব্যবহার করব।",
    "as": "আমি নতুন বেংক বাছি লৈছোঁ আৰু অহা মাহৰ পৰা ইয়াক ব্যৱহাৰ কৰিম।",
    "pa": "ਅਸੀਂ ਨਵਾਂ ਬੈਂਕ ਚੁਣਿਆ ਹੈ ਅਤੇ ਅਗਲੇ ਮਹੀਨੇ ਤੋਂ ਇਸਦੀ ਵਰਤੋਂ ਕਰਾਂਗੇ।",
    "gu": "અમે નવી બેંક પસંદ કરી છે અને આવતા મહિનાથી તેનો ઉપયોગ કરીશું.",
    "or": "ଆମେ ନୂଆ ବ୍ୟାଙ୍କ ବାଛିଛୁ ଏବଂ ଆସନ୍ତା ମାସରୁ ଏହାକୁ ବ୍ୟବହାର କରିବୁ।",
    "ta": "நாங்கள் புதிய வங்கியைத் தேர்ந்தெடுத்தோம், அடுத்த மாதம் முதல் பயன்படுத்துவோம்.",
    "te": "మేము కొత్త బ్యాంకును ఎంచుకున్నాము, వచ్చే నెల నుండి దాన్ని ఉపయోగిస్తాము.",
    "kn": "ನಾವು ಹೊಸ ಬ್ಯಾಂಕ್ ಆಯ್ಕೆ ಮಾಡಿದ್ದೇವೆ ಮತ್ತು ಮುಂದಿನ ತಿಂಗಳಿನಿಂದ ಬಳಸುತ್ತೇವೆ.",
    "ml": "ഞങ്ങൾ പുതിയ ബാങ്ക് തിരഞ്ഞെടുത്തു, അടുത്ത മാസം മുതൽ ഉപയോഗിക്കും.",
    "sat": "ᱟᱞᱮ ᱱᱟᱣᱟ ᱵᱮᱝᱠ ᱵᱟᱪᱷᱟᱣ ᱠᱮᱫᱟ ᱟᱨ ᱦᱤᱡᱩᱜ ᱪᱟᱸᱫᱚ ᱠᱷᱚᱱ ᱵᱮᱵᱷᱟᱨ ᱞᱟᱹᱜᱤᱫ।",
    "mni": "ꯑꯩꯈꯣꯌꯅ ꯑꯅꯧꯕ ꯕꯦꯉ꯭ꯛ ꯈꯅꯈ꯭ꯔꯦ ꯑꯃꯁꯨꯡ ꯇꯨꯡꯒꯤ ꯊꯥꯗꯒꯤ ꯁꯤꯖꯤꯟꯅꯒꯅꯤ꯫",
    "ur": "ہم نے نیا بینک منتخب کیا ہے اور اگلے مہینے سے اسے استعمال کریں گے۔",
    "sd": "اسان نئين بئنڪ کي چونڊيو آهي ۽ ايندڙ مهيني کان ان کي استعمال ڪنداسين.",
    "ks": "اَسۍ کۆر نوٚو بینک ژارُن تہٕ یِیٚنہٕ وٲلؠ ریٚتہٕ پؠٹھ کرو استعمال۔",
}


def test_all_22_scheduled_languages_have_labels_and_provider_codes():
    assert len(translator.SCHEDULED) == 22
    for code in translator.SCHEDULED:
        assert code in translator.LANGUAGE_LABELS and code in translator.SARVAM_CODES
    assert set(SAMPLES) == set(translator.SCHEDULED)


@pytest.mark.parametrize("lang", sorted(SAMPLES))
def test_detects_each_scheduled_language(lang):
    assert detect_language(SAMPLES[lang]) == lang


def test_english_and_code_switched_are_unchanged():
    assert detect_language("We chose the new bank because fees were lower.") == "en"
    assert detect_language("romba late aagudhu, ippo vendam, adhukku namma plan illa") == "ta-Latn"


def test_declared_language_overrides_detection_and_nothing_is_invented():
    r = translate_to_english(SAMPLES["hi"], enabled=True, declared="mai")
    assert r.original_language == "mai" and r.status == "not_translated" and r.text == SAMPLES["hi"]
    assert "Named by the uploader: Maithili" in r.detail


def test_sarvam_and_google_requests_name_the_language(monkeypatch):
    from app.config import get_settings

    sent = []

    class Resp:
        status_code = 200

        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            pass

        def json(self):
            return self.body

    class Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, **kw):
            sent.append((url, kw))
            if "googleapis" in url:
                return Resp({"data": {"translations": [{"translatedText": "We chose a new bank."}]}})
            return Resp({"translated_text": "We chose a new bank."})

    s = get_settings()
    monkeypatch.setattr(translator.httpx, "Client", Client)
    monkeypatch.setattr(s, "TRANSLATOR_API_KEY", "k")
    for provider, url, lang, expect in [("sarvam", "https://api.sarvam.ai", "or", "od-IN"),
                                        ("sarvam", "https://api.sarvam.ai", "sat", "sat-IN"),
                                        ("google", "https://translation.googleapis.com/language/translate/v2", "kok", "gom"),
                                        ("google", "https://translation.googleapis.com/language/translate/v2", "mni", "mni-Mtei")]:
        sent.clear()
        monkeypatch.setattr(s, "TRANSLATOR_PROVIDER", provider)
        monkeypatch.setattr(s, "TRANSLATOR_API_URL", url)
        r = translate_to_english(SAMPLES[lang], enabled=True)
        assert r.status == "translated" and r.text == "We chose a new bank."
        body = sent[0][1]["json"]
        assert (body.get("source_language_code") or body.get("source")) == expect
        if provider == "sarvam":
            assert body["model"] == "sarvam-translate:v1" and sent[0][0] == "https://api.sarvam.ai/translate"


def test_upload_with_a_named_language(client, founder):
    r = client.post("/api/documents/text", headers=founder, json={
        "title": "SAMPLE Maithili note", "text": SAMPLES["mai"] + " " + SAMPLES["mai"], "visibility": "private",
        "startup": "AgroSense", "language": "mai"})
    assert r.status_code == 200, r.text
    assert r.json()["original_language"] == "mai"
    client.delete(f"/api/documents/{r.json()['id']}", headers=founder)
