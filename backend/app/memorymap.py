"""Memory Map: the organisation's memory as one graph you can see, filter and search.

Nodes are startups (and the hub), memory units (decisions, problems, fixes, lessons, stops, changes, facts) and
the people, systems, policies and projects named in them. Edges are the links the engine already keeps:
a memory belongs to its startup; ``edges`` (supersedes, contradicts, solves, lesson_from, similar_to);
``layer_edges`` between claims and entities (caused_by, depends_on, owned_by, conflicts_with); and an entity
is linked to each memory whose text names it.

Permissions: every row comes from ``access.memories`` / ``access.edges`` / ``layer.entities_visible``, which
filter by the user's scope inside the SQL query. Nothing is filtered after the fact; the view filters
(startup, kind, dates) only narrow what the user may already see.

Speed: the full graph for a scope is cached and rebuilt only when the data changes (the retrieval data version
plus memory and link counts), so filters, search and node details answer from memory.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException

from . import access, db, layer, retrieval

ENTITY_TYPES = ("person", "system", "policy", "project", "topic")
MEMORY_LINKS = ("supersedes", "contradicts", "solves", "lesson_from", "similar_to")
LAYER_LINKS = ("caused_by", "depends_on", "owned_by", "conflicts_with", "supersedes")
HUB = "hub"

_cache: Dict[str, Tuple[Tuple, Dict[str, Any]]] = {}
_lock = threading.Lock()


def _version() -> Tuple:
    sq = lambda stmt: stmt.scalar_subquery()  # noqa: E731
    r = db.one(db.select(
        sq(db.select(db.func.count()).select_from(db.memories)).label("m"),
        sq(db.select(db.func.count()).select_from(db.memories).where(db.memories.c.status != "active")).label("s"),
        sq(db.select(db.func.count()).select_from(db.layer_edges)).label("l"),
        sq(db.select(db.func.count()).select_from(db.entities)).label("n")))
    return retrieval._data_version() + (int(r["m"] or 0), int(r["s"] or 0), int(r["l"] or 0), int(r["n"] or 0))


def _short(text: str, n: int = 90) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _name_pattern(names: Sequence[str]) -> Optional[re.Pattern]:
    names = [n for n in names if n and len(n) >= 3]
    if not names:
        return None
    # case-sensitive: names are proper nouns ("Date" the label must not match "date")
    return re.compile(r"\b(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")\b")


def _build(scope: access.Scope) -> Dict[str, Any]:
    mems = access.memories(scope)
    docs = {d["id"]: d for d in db.rows(
        db.select(db.documents.c.id, db.documents.c.title, db.documents.c.filename, db.documents.c.doc_date,
                  db.documents.c.startup).where(access.documents_clause(scope)))}
    nodes: Dict[str, Dict[str, Any]] = {}
    edges: List[Dict[str, Any]] = []

    def group(startup: Optional[str]) -> str:
        return f"startup:{startup}" if startup else f"startup:{HUB}"

    for m in mems:
        g = group(m["startup"])
        if g not in nodes:
            nodes[g] = {"id": g, "type": "startup", "label": m["startup"] or "Hub-wide", "startup": m["startup"]}
        d = docs.get(m["document_id"], {})
        nodes[m["id"]] = {
            "id": m["id"], "type": "memory", "kind": m["kind"], "label": _short(m["statement"]),
            "startup": m["startup"], "status": m["status"], "date": (m["valid_from"] or d.get("doc_date") or "")[:10],
            "has_why": bool(m["why"]), "document_id": m["document_id"], "chunk_id": m["chunk_id"],
            "document": d.get("filename") or d.get("title", ""),
            "_text": f"{m['statement']} {m['why'] or ''} {m['who'] or ''} {m['alternatives'] or ''}",
        }
        edges.append({"source": m["id"], "target": g, "relation": "in"})

    for e in access.edges(scope):
        if e["relation"] in MEMORY_LINKS and e["source_id"] in nodes and e["target_id"] in nodes:
            edges.append({"source": e["source_id"], "target": e["target_id"], "relation": e["relation"],
                          "reasoning": e["reasoning"] or ""})

    # entities named in documents the user can read; a team is its startup's node, not a second node
    startup_names = {n["label"].lower(): k for k, n in nodes.items() if n["type"] == "startup"}
    ents = layer.entities_visible(scope)
    ent_node: Dict[str, str] = {}
    for e in ents.values():
        if e["type"] == "team":
            if e["name"].lower() in startup_names:
                ent_node[e["id"]] = startup_names[e["name"].lower()]
            continue
        if e["type"] not in ENTITY_TYPES:
            continue
        nodes[e["id"]] = {"id": e["id"], "type": "entity", "kind": e["type"], "label": e["name"],
                          "status": e["status"], "aliases": e.get("aliases") or []}
        ent_node[e["id"]] = e["id"]
        pat = _name_pattern([e["name"], *(e.get("aliases") or [])])
        if pat is None:
            continue
        for m in mems:
            if pat.search(nodes[m["id"]]["_text"]):
                edges.append({"source": e["id"], "target": m["id"], "relation": "named_in"})

    # cause, dependency and ownership links between claims (shown through their memory) and entities
    claim_mem = {c["id"]: c["memory_id"] for c in db.rows(
        db.select(db.claims.c.id, db.claims.c.memory_id).where(
            db.claims.c.document_id.in_(access.visible_doc_ids(scope))))}

    def endpoint(x: str) -> Optional[str]:
        if x in ent_node:
            return ent_node[x]
        m = claim_mem.get(x)
        return m if m in nodes else None
    for e in layer.edges_visible(scope):
        if e["relation"] not in LAYER_LINKS:
            continue
        a, b = endpoint(e["from_id"]), endpoint(e["to_id"])
        if a and b and a != b:
            edges.append({"source": a, "target": b, "relation": e["relation"], "reasoning": e["reasoning"] or ""})

    # one edge per (pair, relation)
    seen, uniq = set(), []
    for e in edges:
        k = (e["source"], e["target"], e["relation"])
        if k not in seen:
            seen.add(k)
            uniq.append(e)
    degree: Dict[str, int] = {}
    for e in uniq:
        degree[e["source"]] = degree.get(e["source"], 0) + 1
        degree[e["target"]] = degree.get(e["target"], 0) + 1
    for k, n in nodes.items():
        n["degree"] = degree.get(k, 0)
    by_chunk: Dict[str, List[str]] = {}
    by_doc: Dict[str, List[str]] = {}
    for n in nodes.values():
        if n["type"] == "memory":
            if n["chunk_id"]:
                by_chunk.setdefault(n["chunk_id"], []).append(n["id"])
            by_doc.setdefault(n["document_id"], []).append(n["id"])
    return {"nodes": nodes, "edges": uniq, "by_chunk": by_chunk, "by_doc": by_doc}


def _graph(scope: access.Scope) -> Dict[str, Any]:
    version = _version()
    with _lock:
        hit = _cache.get(scope.key)
        if hit and hit[0] == version:
            return hit[1]
    g = _build(scope)
    with _lock:
        _cache[scope.key] = (version, g)
        if len(_cache) > 64:
            _cache.pop(next(iter(_cache)))
    return g


def _public(n: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in n.items() if not k.startswith("_") and k != "chunk_id"}


def view(scope: access.Scope, startup: str = "", kinds: Sequence[str] = (), since: str = "", until: str = "",
         entities: bool = True, q: str = "") -> Dict[str, Any]:
    """The graph narrowed by the view filters, with search matches when ``q`` is given."""
    t0 = time.time()
    g = _graph(scope)
    nodes, edges = g["nodes"], g["edges"]
    keep = set()
    for k, n in nodes.items():
        if n["type"] != "memory":
            continue
        if startup and (n["startup"] or HUB) != startup:
            continue
        if kinds and n["kind"] not in kinds:
            continue
        if since and n["date"] and n["date"] < since:
            continue
        if until and n["date"] and n["date"] > until:
            continue
        keep.add(k)
    pairs = [(e["source"], e["target"]) for e in edges] + [(e["target"], e["source"]) for e in edges]
    mem_keep = set(keep)
    # a startup is shown when one of its kept memories is; never reached through an entity
    keep |= {b for a, b in pairs if a in mem_keep and nodes[b]["type"] == "startup"}
    if entities:  # people, systems and policies linked to a kept memory or a kept startup
        anchors = set(keep)
        keep |= {b for a, b in pairs if a in anchors and nodes[b]["type"] == "entity"}
    out_edges = [e for e in edges if e["source"] in keep and e["target"] in keep]
    matches = search(scope, q, g, keep) if q.strip() else []
    counts: Dict[str, int] = {}
    for k in keep:
        n = nodes[k]
        key = n["kind"] if n["type"] != "startup" else "startup"
        counts[key] = counts.get(key, 0) + 1
    return {"nodes": [_public(nodes[k]) for k in keep], "edges": out_edges, "matches": matches, "counts": counts,
            "total": {"nodes": len(nodes), "edges": len(edges)}, "ms": int(1000 * (time.time() - t0))}


def search(scope: access.Scope, q: str, g: Dict[str, Any], keep: set) -> List[Dict[str, Any]]:
    """Memories and entities for a question: Echo's retrieval (same scope) mapped onto the graph, plus names."""
    nodes = g["nodes"]
    scores: Dict[str, Tuple[float, str]] = {}

    def add(nid: str, s: float, why: str) -> None:
        if nid in keep and s > scores.get(nid, (0.0, ""))[0]:
            scores[nid] = (s, why)
    res = retrieval.search(scope, q, top_k=12)
    top = max((h.score for h in res.hits), default=0.0) or 1.0
    for rank, h in enumerate(res.hits):
        s = h.score / top
        for nid in g["by_chunk"].get(h.chunk_id, []):
            add(nid, s, f"retrieved passage #{rank + 1}")
        for nid in g["by_doc"].get(h.row["document_id"], []):
            add(nid, 0.6 * s, f"from retrieved document #{rank + 1}")
    terms = [t for t in retrieval.content_terms(q) if len(t) > 2]
    for nid, n in nodes.items():
        if n["type"] == "entity" and re.search(r"\b" + re.escape(n["label"].lower()) + r"\b", q.lower()):
            add(nid, 1.0, "named in the question")
        elif n["type"] == "memory" and terms:
            text = n["_text"].lower()
            hit = sum(1 for t in terms if t in text) / len(terms)
            if hit >= 0.5:
                add(nid, 0.5 * hit, f"{int(100 * hit)}% of the question's words")
    ranked = sorted(scores.items(), key=lambda kv: -kv[1][0])[:20]
    return [{"id": k, "score": round(s, 3), "why": w, "label": nodes[k]["label"], "type": nodes[k]["type"],
             "kind": nodes[k].get("kind")} for k, (s, w) in ranked]


def node(scope: access.Scope, node_id: str) -> Dict[str, Any]:
    """Details of one node, with its neighbours and the evidence behind a memory."""
    g = _graph(scope)
    n = g["nodes"].get(node_id)
    if not n:
        raise HTTPException(404, "Not found.")
    links = []
    for e in g["edges"]:
        if node_id in (e["source"], e["target"]):
            other = e["target"] if e["source"] == node_id else e["source"]
            o = g["nodes"][other]
            links.append({"relation": e["relation"], "direction": "out" if e["source"] == node_id else "in",
                          "reasoning": e.get("reasoning", ""), "node": _public(o)})
    out: Dict[str, Any] = {"node": _public(n), "links": links}
    if n["type"] == "memory":
        m = access.memory(scope, node_id)  # re-checked in SQL
        out["memory"] = {k: m[k] for k in ("statement", "why", "who", "alternatives", "status", "valid_from",
                                           "invalid_at", "confidence", "verified")}
        span = ""
        if m["chunk_id"]:
            c = db.one(db.select(db.chunks.c.text).where(db.chunks.c.id == m["chunk_id"]))
            span = (c or {}).get("text", "")
        out["evidence"] = {"document_id": n["document_id"], "document": n["document"], "date": n["date"],
                           "span": _short(span, 600)}
    elif n["type"] == "entity":
        ent = layer.entities_visible(scope).get(node_id) or {}
        out["mentions"] = [{"document_id": x["document_id"], "role": x["role"], "span": _short(x["span"], 200)}
                           for x in ent.get("mentions", [])][:12]
    else:
        kinds: Dict[str, int] = {}
        for lk in links:
            if lk["node"]["type"] == "memory":
                kinds[lk["node"]["kind"]] = kinds.get(lk["node"]["kind"], 0) + 1
        out["kinds"] = kinds
    return out


def invalidate() -> None:
    with _lock:
        _cache.clear()
