"""The LLM paths, with the model replaced by a stub: replies are validated, never trusted."""

from conftest import login


def test_llm_answer_citations_are_checked(client, monkeypatch):
    from app import ask, llm

    monkeypatch.setattr(llm, "enabled", lambda: True)
    # The model cites a passage that was never supplied ([9]) and one that was ([1]).
    monkeypatch.setattr(llm, "chat", lambda *a, **k: "Northbank's sandbox was delayed [1]. Also see [9].")
    h = login(client, "manager")
    body = client.post("/api/ask", headers=h, json={"question": "Why did PayKirana switch away from Northbank?"}).json()
    assert body["engine"] == "llm"
    assert "[9]" not in body["answer"] and "[1]" in body["answer"]
    ns = [c["n"] for c in body["citations"]]
    assert 1 in ns and 9 not in ns  # a "later superseded" note may add the newer record as another citation
    assert all(f"[{n}]" in body["answer"] for n in ns)


def test_llm_answer_without_valid_citation_falls_back(client, monkeypatch):
    from app import llm

    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: "Because of reasons [7].")
    h = login(client, "manager")
    body = client.post("/api/ask", headers=h, json={"question": "Why did PayKirana switch away from Northbank?"}).json()
    assert body["engine"] == "extractive" and body["citations"]


def test_llm_discovery_evidence_must_be_supplied(client, monkeypatch):
    from app import access, db, discovery, llm

    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"applicable": True, "why": "made up",
                                                           "evidence": ["not-a-real-chunk"], "confidence": 0.9})
    founder = db.one(db.select(db.users).where(db.users.c.username == "founder"))
    verdicts = discovery.find(access.scope_of(founder), "Gateway modem browns out before dawn; sensor data missing.",
                              "issue", "AgroSense")
    assert verdicts and not any(v["applicable"] for v in verdicts if v["engine"] == "llm")


def test_llm_extraction_drops_ungrounded_units(monkeypatch):
    from app import extract, llm

    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"units": [
        {"kind": "decision", "statement": "We will use LoRa radios for the farm nodes.", "confidence": 0.9},
        {"kind": "decision", "statement": "The company raised a large Series B from Sequoia partners.", "confidence": 0.9},
    ]})
    units = extract.llm_units("c1", "Decision", "Decision: we will use LoRa radios for the farm nodes.", "t")
    assert [u.statement for u in units] == ["We will use LoRa radios for the farm nodes."]
