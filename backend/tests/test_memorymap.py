"""Memory Map: the graph, its filters and search, node details, and that it never shows what a role may not read."""

from conftest import login


def _map(client, h, **params):
    r = client.get("/api/memory/map", params=params, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_map_has_startups_memories_entities_and_links(client, manager):
    g = _map(client, manager)
    types = {n["type"] for n in g["nodes"]}
    assert {"startup", "memory", "entity"} <= types
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    rels = {e["relation"] for e in g["edges"]}
    assert "in" in rels and "named_in" in rels
    # every memory hangs off its startup (or the hub)
    owned = {e["source"] for e in g["edges"] if e["relation"] == "in"}
    assert {n["id"] for n in g["nodes"] if n["type"] == "memory"} <= owned


def test_filters_narrow_the_view(client, manager):
    g = _map(client, manager, startup="VitalLink", kinds="decision,solution", entities="false")
    mems = [n for n in g["nodes"] if n["type"] == "memory"]
    assert mems and all(n["startup"] == "VitalLink" and n["kind"] in ("decision", "solution") for n in mems)
    assert not [n for n in g["nodes"] if n["type"] == "entity"]
    dated = _map(client, manager, since="2026-01-01")
    assert all(n["date"] >= "2026-01-01" for n in dated["nodes"] if n["type"] == "memory" and n["date"])


def test_search_maps_retrieval_onto_the_graph(client, manager):
    g = _map(client, manager, q="How did VitalLink fix the telemetry dropouts at night?")
    assert g["matches"]
    by_id = {n["id"]: n for n in g["nodes"]}
    top = [by_id[m["id"]] for m in g["matches"][:5]]
    assert any("vitallink" in (n.get("document") or "").lower() for n in top)


def test_node_detail_has_evidence_and_links(client, manager):
    g = _map(client, manager)
    mem = next(n for n in g["nodes"] if n["type"] == "memory" and n["degree"] > 1)
    d = client.get("/api/memory/map/node", params={"id": mem["id"]}, headers=manager).json()
    assert d["memory"]["statement"] and d["evidence"]["document"] and d["links"]
    assert client.get("/api/memory/map/node", params={"id": "no-such-node"}, headers=manager).status_code == 404


def test_founder_sees_less_and_cannot_open_hidden_records(client, manager):
    founder = login(client, "founder")
    everything = {n["id"]: n for n in _map(client, manager)["nodes"]}
    mine = {n["id"] for n in _map(client, founder)["nodes"]}
    assert mine < set(everything)
    hidden = [i for i, n in everything.items() if n["type"] == "memory" and i not in mine]
    assert hidden
    for i in hidden[:5]:
        assert client.get("/api/memory/map/node", params={"id": i}, headers=founder).status_code == 404


def test_visibility_change_reaches_a_cached_map(client, manager, founder):
    """A cached map must not outlive a visibility change (the change alters no row count)."""
    text = ("SAMPLE. Decision: GreenHaul decided to fit Zephyrion door sensors to every reefer truck, "
            "because the old tags dropped readings whenever the doors were shut.")
    r = client.post("/api/documents/text", headers=manager, json={
        "title": "SAMPLE Zephyrion sensor decision", "text": text, "startup": "GreenHaul",
        "visibility": "programme", "doc_date": "2026-11-20"})
    assert r.status_code == 200, r.text
    doc_id = r.json()["id"]
    seen = lambda h: any("Zephyrion" in n["label"] for n in _map(client, h)["nodes"])  # noqa: E731
    try:
        assert seen(manager) and seen(founder)  # programme visibility: every founder may read it; map now cached
        assert client.patch(f"/api/documents/{doc_id}", headers=manager, json={"visibility": "private"}).status_code == 200
        assert seen(manager)
        assert not seen(founder)
        hits = _map(client, founder, q="Zephyrion door sensors")["matches"]
        assert not any("Zephyrion" in m["label"] for m in hits)
    finally:
        client.delete(f"/api/documents/{doc_id}", headers=manager)


def test_startup_filter_shows_no_other_startup_through_a_shared_entity(client, manager):
    g = _map(client, manager, startup="PayKirana", kinds="decision")
    assert {n["label"] for n in g["nodes"] if n["type"] == "startup"} == {"PayKirana"}
    ids = {n["id"] for n in g["nodes"]}
    mems = {n["id"] for n in g["nodes"] if n["type"] == "memory"}
    anchors = mems | {n["id"] for n in g["nodes"] if n["type"] == "startup"}
    # a startup shown has a record shown; a person, system or policy shown links to a record or startup shown
    for n in g["nodes"]:
        if n["type"] != "memory":
            near = mems if n["type"] == "startup" else anchors
            assert any((e["source"] == n["id"] and e["target"] in near) or (e["target"] == n["id"] and e["source"] in near)
                       for e in g["edges"]), n["label"]
    # the investor CRM PayKirana depends on stays, even though AgroSense (which also uses it) is not shown
    assert any(n["label"] == "investor CRM" for n in g["nodes"])
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
