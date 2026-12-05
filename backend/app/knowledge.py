"""Déjà vu radar and grounded Q&A, both on HippoRAG retrieval and both tracked as runs."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from . import db
from .analyzer import GemmaClient
from .governance import get_settings_values
from .hipporag import retrieve
from .models import AskRequest
from .pipeline import keyword_overlap
from .tracking import tracked

QA_SYSTEM_PROMPT = """You are TRIVORA, an incubation hub's institutional-memory assistant.
Answer ONLY from the retrieved memories and evolution edges given to you.
1. Cite every factual sentence inline exactly as [Doc Title, YYYY-MM-DD], using titles and dates from the context.
2. When edges show a decision was SUPERSEDED or a rejection became REVOKED_CANDIDATE, say so and why.
3. If the context does not answer the question, say what is missing. Never invent facts."""


def _memories_by_id(ids: List[str]) -> Dict[str, Dict[str, Any]]:
    if not ids:
        return {}
    ms = db.rows(db.select(db.memories).where(db.memories.c.id.in_(ids)))
    docs = {d["id"]: d for d in db.rows(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.original_language)
                                         .where(db.documents.c.id.in_({m["document_id"] for m in ms})))}
    out = {}
    for m in ms:
        m.pop("embedding", None)
        d = docs.get(m["document_id"], {})
        m["doc_title"] = d.get("title", "Unknown document")
        m["original_language"] = d.get("original_language", "en")
        out[m["id"]] = m
    return out


def _edges_for(mid: str) -> List[Dict[str, Any]]:
    return db.rows(db.select(db.edges).where((db.edges.c.source_memory_id == mid) | (db.edges.c.target_memory_id == mid)))


def _retrieval_params() -> Dict[str, Any]:
    s = get_settings_values()
    return {"damping": s["ppr_damping"], "passage_node_weight": s["passage_node_weight"],
            "linking_top_k": int(s["linking_top_k"]), "synonym_threshold": s["synonym_threshold"]}


def _recommend(m: Dict[str, Any], changed_by: List[Dict[str, Any]]) -> Tuple[str, str]:
    newer = changed_by[0]["summary"] if changed_by else ""
    t, st = m["memory_type"], m["status"]
    if t == "REJECTED_DECISION" and st == "REVOKED_CANDIDATE":
        return "opportunity", f"The blocker behind this rejection has since been lifted ('{newer}'). Worth revisiting — check the new constraint before you plan around the old 'no'."
    if t == "REJECTED_DECISION":
        return "repeat-risk", f"{m['project_name']} already tried and rejected this. Show how you will handle '{m['rationale_or_constraint'][:140]}' before going further, or talk to the {m['team_name']}."
    if t == "DECISION" and st == "SUPERSEDED":
        return "superseded", f"This decision was later replaced ('{newer}'). Follow the newer decision, not this one."
    if t == "DECISION":
        return "reuse", f"An active decision already covers this in {m['project_name']}. Reuse its reasoning and ask the {m['team_name']} what they learned."
    if t == "PROBLEM_SOLUTION":
        return "reuse", f"A known problem with a known fix. Apply {m['project_name']}'s solution before building your own."
    return "changed", f"The ground changed on {m['memory_date'][:10]}. Check what this unlocks or rules out for your plan."


def deja_vu(query_text: str, current_project: str, top_k: int, user: Dict[str, Any]) -> Dict[str, Any]:
    s = get_settings_values()
    params = _retrieval_params()
    with tracked("retrieval", f"Déjà vu · {query_text[:60]}", user["username"],
                 {"kind": "deja_vu", "top_k": top_k, **params}) as run:
        with run.step("HippoRAG retrieve") as st:
            res = retrieve(query_text, top_k=max(15, top_k * 3), **params)
            st["detail"] = f"{res.mode} · linked {', '.join(p for p, _ in res.linked_phrases) or 'no phrases'}"
            st["counts"] = {"candidates": len(res.ranked), **res.graph_stats}
        with run.step("Score & explain") as st:
            mems = _memories_by_id([mid for mid, _ in res.ranked])
            alerts = []
            for mid, ppr in res.ranked:
                m = mems.get(mid)
                if not m:
                    continue
                dense = max(0.0, res.dense.get(mid, 0.0))
                kw = keyword_overlap(query_text, f"{m['summary']} {m['rationale_or_constraint']} {m['project_name']}")
                score = 0.5 * ppr + 0.3 * dense + 0.2 * kw
                if score < s["deja_vu_threshold"]:
                    continue
                edges = _edges_for(mid)
                other_ids = [e["source_memory_id"] if e["target_memory_id"] == mid else e["target_memory_id"] for e in edges]
                others = _memories_by_id(other_ids)
                changed_by = [others[e["source_memory_id"]] for e in edges
                              if e["target_memory_id"] == mid and e["source_memory_id"] in others]
                pending = db.count(db.proposals, (db.proposals.c.target_memory_id == mid) &
                                   db.proposals.c.state.in_(["open", "need_info"]))
                kind, action = _recommend(m, changed_by)
                evolution = []
                for e in edges:
                    oid = e["source_memory_id"] if e["target_memory_id"] == mid else e["target_memory_id"]
                    o = others.get(oid)
                    if o:
                        evolution.append({"relation_type": e["relation_type"], "direction": "in" if e["target_memory_id"] == mid else "out",
                                          "reasoning": e["reasoning"], "summary": o["summary"], "project": o["project_name"],
                                          "date": o["memory_date"], "doc_title": o["doc_title"], "memory_id": oid})
                if changed_by:
                    changed = "; ".join(f"{c['memory_date'][:10]}: {c['summary']} ({c['project_name']})" for c in changed_by)
                elif pending:
                    changed = f"{pending} proposed change(s) waiting in Review — not yet confirmed."
                else:
                    changed = "Nothing recorded since. The original reasoning still stands."
                alerts.append({
                    "memory_id": mid, "memory_type": m["memory_type"], "status": m["status"], "kind": kind,
                    "past_match": m["summary"], "past_project": m["project_name"], "past_team": m["team_name"],
                    "past_date": m["memory_date"], "why_it_happened_then": m["rationale_or_constraint"],
                    "what_has_changed_since": changed, "recommended_action": action, "evolution": evolution,
                    "relevance_score": round(score, 4), "verified": bool(m["verified"]),
                    "score_breakdown": {"ppr": round(ppr, 3), "dense": round(dense, 3), "keyword": round(kw, 3)},
                    "source_doc_id": m["document_id"], "source_doc_title": m["doc_title"],
                    "original_language": m["original_language"], "pending_proposals": pending,
                })
            alerts.sort(key=lambda a: a["relevance_score"], reverse=True)
            alerts = alerts[:top_k]
            st["counts"] = {"alerts": len(alerts)}
        run.log_metrics({"alerts": len(alerts), "top_score": alerts[0]["relevance_score"] if alerts else 0.0,
                         "linked_phrases": len(res.linked_phrases)})
        run.set_tag("mode", res.mode)
    return {
        "query_text": query_text, "current_project": current_project, "deja_vu_detected": bool(alerts),
        "alerts": alerts, "linked_phrases": res.linked_phrases, "retrieval_mode": res.mode, "run_id": run.id,
        "projects_referenced_count": len({a["past_project"] for a in alerts}),
        "documents_referenced_count": len({a["source_doc_id"] for a in alerts}),
        "top_relevance_score": alerts[0]["relevance_score"] if alerts else 0.0,
    }


def _citation(m: Dict[str, Any], rel: float, hop: int) -> Dict[str, Any]:
    return {"memory_id": m["id"], "document_id": m["document_id"], "doc_title": m["doc_title"],
            "doc_date": m["memory_date"][:10], "project_name": m["project_name"], "team_name": m["team_name"],
            "memory_type": m["memory_type"], "status": m["status"], "summary": m["summary"],
            "rationale_or_constraint": m["rationale_or_constraint"], "relevance": round(rel, 3), "hop_depth": hop}


def grounding_score(answer: str, citations: List[Dict[str, Any]]) -> Tuple[int, str, List[Dict[str, Any]]]:
    """Per-claim check: a sentence is supported only if it cites a retrieved source AND its words
    overlap that source's memory text. Uncited factual sentences count against the score."""
    if not citations:
        return 0, "No memories were retrieved, so nothing in the answer is grounded.", []
    by_title: Dict[str, List[Dict[str, Any]]] = {}
    for c in citations:
        by_title.setdefault(c["doc_title"].lower(), []).append(c)
    claims: List[str] = []
    for line in answer.splitlines():
        line = line.strip().lstrip("-*• ").strip()
        if not line:
            continue
        # A line that carries a citation is one claim (the citation covers the line); otherwise sentences.
        parts = [line] if re.search(r"\[[^\]]+,\s*\d{4}-\d{2}-\d{2}\]", line) else re.split(r"(?<=[.!?])\s+", line)
        claims += [p for p in parts if len(re.sub(r"\[[^\]]+\]|\*\*", "", p).strip()) > 25]
    checked = []
    supported = 0
    for claim in claims:
        cites = re.findall(r"\[([^\],]+),\s*(\d{4}-\d{2}-\d{2})\]", claim)
        body = re.sub(r"\[[^\]]+\]", "", claim)
        best = 0.0
        matched = False
        for title, _date in cites:
            for c in by_title.get(title.strip().lower(), []):
                matched = True
                best = max(best, keyword_overlap(body, f"{c['summary']} {c['rationale_or_constraint']} {c['project_name']}"))
        ok = matched and best >= 0.25
        supported += 1 if ok else 0
        checked.append({"claim": claim[:300], "cited": matched, "support": round(best, 2), "supported": ok})
    if not claims:
        return 50, "The answer makes no checkable claims.", []
    score = int(round(100 * supported / len(claims)))
    return score, (f"{supported} of {len(claims)} claim(s) cite a retrieved source and match its content "
                   f"({len(citations)} source memories)."), checked


def _fallback_answer(question: str, cits: List[Dict[str, Any]], edges: List[str]) -> str:
    if not cits:
        return ("Nothing in the hub's memory matches this yet. Ingest the pitch notes, mentor reviews or "
                "postmortems that cover it, then ask again.")
    lines = []
    groups = [("Decided", lambda c: c["memory_type"] == "DECISION" and c["status"] == "ACTIVE"),
              ("Rejected", lambda c: c["memory_type"] == "REJECTED_DECISION" and c["status"] == "ACTIVE"),
              ("Worth revisiting (blocker lifted)", lambda c: c["status"] == "REVOKED_CANDIDATE"),
              ("Superseded", lambda c: c["status"] == "SUPERSEDED"),
              ("What changed", lambda c: c["memory_type"] == "CONSTRAINT_CHANGE"),
              ("Problems solved", lambda c: c["memory_type"] == "PROBLEM_SOLUTION")]
    used = set()
    for label, pred in groups:
        items = [c for c in cits if pred(c) and c["memory_id"] not in used][:3]
        if not items:
            continue
        lines.append(f"**{label}**")
        for c in items:
            used.add(c["memory_id"])
            lines.append(f"- {c['project_name']}: {c['summary']}. {c['rationale_or_constraint']} "
                         f"[{c['doc_title']}, {c['doc_date']}]")
    if edges:
        lines.append("**How it evolved**")
        lines += [f"- {e}" for e in edges[:4]]
    return "\n".join(lines)


def ask(req: AskRequest, user: Dict[str, Any]) -> Dict[str, Any]:
    s = get_settings_values()
    params = _retrieval_params()
    recent = [m.content for m in req.history[-4:] if m.role == "user"]
    query = " ".join([*recent[-2:], req.question]).strip()
    with tracked("retrieval", f"Ask · {req.question[:60]}", user["username"],
                 {"kind": "ask", "project_filter": req.project_filter or "", **params}) as run:
        with run.step("HippoRAG retrieve") as st:
            restrict = None
            if req.project_filter:
                restrict = {r["id"] for r in db.rows(db.select(db.memories.c.id).where(
                    db.func.lower(db.memories.c.project_name) == req.project_filter.lower()))} or None
            res = retrieve(query, top_k=5, restrict_to=restrict, **params)
            st["detail"] = f"{res.mode} · linked {', '.join(p for p, _ in res.linked_phrases) or 'no phrases'}"
            st["counts"] = {"seeds": len(res.ranked)}
        with run.step("1-hop evolution") as st:
            seeds = [(mid, sc) for mid, sc in res.ranked if sc >= 0.05][:5]
            mems = _memories_by_id([mid for mid, _ in seeds])
            cits: Dict[str, Dict[str, Any]] = {mid: _citation(mems[mid], sc, 0) for mid, sc in seeds if mid in mems}
            edge_lines: List[str] = []
            for mid, _ in seeds:
                for e in _edges_for(mid):
                    pair = _memories_by_id([e["source_memory_id"], e["target_memory_id"]])
                    a, b = pair.get(e["source_memory_id"]), pair.get(e["target_memory_id"])
                    if not a or not b:
                        continue
                    line = (f"{a['summary']} [{a['doc_title']}, {a['memory_date'][:10]}] — {e['relation_type']} → "
                            f"{b['summary']} [{b['doc_title']}, {b['memory_date'][:10]}]")
                    if line not in edge_lines:
                        edge_lines.append(line)
                    for o in (a, b):
                        if o["id"] not in cits:
                            cits[o["id"]] = _citation(o, 0.5, 1)
            citations = list(cits.values())
            st["counts"] = {"citations": len(citations), "edges": len(edge_lines)}
        with run.step("Answer") as st:
            gemma = GemmaClient()
            answer: Optional[str] = None
            if gemma.is_configured and s["llm_enabled"] and citations:
                ctx = "\n".join(f"- [{c['doc_title']}, {c['doc_date']}] ({c['project_name']} · {c['memory_type']} · "
                                f"{c['status']}) {c['summary']} — {c['rationale_or_constraint']}" for c in citations)
                hist = "\n".join(f"{m.role.upper()}: {m.content}" for m in req.history[-6:])
                answer = gemma.generate_text(QA_SYSTEM_PROMPT, f"HISTORY:\n{hist or 'none'}\n\nMEMORIES:\n{ctx}\n\n"
                                             f"EDGES:\n" + ("\n".join(edge_lines) or "none") +
                                             f"\n\nQUESTION: {req.question}")
                st["detail"] = "Gemma answer" if answer else "Gemma did not answer; composed from memories"
            if not answer:
                answer = _fallback_answer(req.question, citations, edge_lines)
                st["status"] = "stubbed" if citations else "skipped"
                st["detail"] = st.get("detail") or "Composed directly from the retrieved memories (no LLM in use)."
        with run.step("Grounding check") as st:
            score, explanation, claims = grounding_score(answer, citations)
            st["detail"] = explanation
        run.log_metrics({"grounding_score": score, "citations": len(citations), "edges": len(edge_lines)})
        run.set_tag("mode", res.mode)
    return {"answer": answer, "grounding_score": score, "grounding_explanation": explanation, "claims": claims,
            "citations": citations, "traversed_edges_count": len(edge_lines), "linked_phrases": res.linked_phrases,
            "retrieval_mode": res.mode, "run_id": run.id}
