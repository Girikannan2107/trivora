"""Forgotten Knowledge Discovery.

When a new issue or idea arrives, Echo looks for knowledge the hub already has but has forgotten:

* ``past_solution``       — another startup solved the same problem (and how, and with what result)
* ``recurring_problem``   — the same problem was seen before, without a recorded fix
* ``cemetery_warning``    — a similar idea was tried and stopped (with *what changed since*)
* ``unused_lesson``       — a published lesson that applies

Steps (one tracked ``discovery`` run): candidates from hybrid retrieval *in the recipient's access
scope* (other startups only) → judge each candidate (LLM when configured, else the mechanism check:
a match needs a shared **symptom** and a shared **domain**, so a look-alike that only shares
wording is rejected) → evidence check (cited chunk ids must be among those supplied) → store every
verdict, notify the recipient of the applicable ones. Recipients rate each match; the ratings feed
the evaluation.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

from fastapi import HTTPException

from . import access, cemetery, db, llm, retrieval
from .concepts import concept_tokens, kinds, label
from .governance import audit_event, setting
from .security import public_user
from .tracking import tracked

TRIGGER_KINDS = ("issue", "idea")


def _labels(names: Set[str]) -> str:
    return ", ".join(label(n) for n in sorted(names)) or "none"


def _doc_text(doc_id: str) -> str:
    return "\n".join(c["text"] for c in db.rows(db.select(db.chunks.c.text).where(db.chunks.c.document_id == doc_id)
                                                 .order_by(db.chunks.c.ord)))


def _section_text(doc_id: str, *names: str) -> str:
    rows = db.rows(db.select(db.chunks.c.section, db.chunks.c.text).where(db.chunks.c.document_id == doc_id))
    out = [r["text"] for r in rows if (r["section"] or "").lower().strip() in names]
    return re.sub(r"\s+", " ", " ".join(out)).strip()


def _contact(doc: Dict[str, Any]) -> str:
    c = _section_text(doc["id"], "contact", "owner")
    if c:
        return c[:200]
    if doc.get("startup"):
        s = db.one(db.select(db.startups.c.contact).where(db.startups.c.name == doc["startup"]))
        if s and s["contact"]:
            return f"{s['contact']} (startup contact)"
    return "unknown"


# ---- judging ---------------------------------------------------------------

JUDGE_PROMPT = """A founder at the incubation hub reported the NEW item below. A candidate record from another startup follows,
as numbered passages. Decide whether the candidate is genuinely applicable: the same underlying mechanism or cause, not
just similar words. Return {{"applicable": true|false, "why": "<one or two sentences>", "differs": "<what is different>",
"what_done": "<what the other team did, only if stated>", "outcome": "<the result, only if stated>",
"evidence": ["<passage ids you relied on>"], "confidence": 0.0-1.0}}.

NEW ITEM
{item}

CANDIDATE PASSAGES
{passages}"""


def judge_issue(item_text: str, cand_doc: Dict[str, Any], passages: List[Dict[str, Any]],
                scope_key: str) -> Dict[str, Any]:
    cand_text = _doc_text(cand_doc["id"])
    ic, cc = concept_tokens(item_text), concept_tokens(cand_text)
    shared = ic & cc
    sym, dom = kinds(shared, "symptom"), kinds(shared, "domain")
    solutions = db.rows(db.select(db.memories).where(db.and_(db.memories.c.document_id == cand_doc["id"],
                                                             db.memories.c.kind == "solution")))
    outcome = _section_text(cand_doc["id"], "outcome", "results", "result")
    supplied = {p["chunk_id"] for p in passages}
    evidence = [m["chunk_id"] for m in solutions if m["chunk_id"]] + [p["chunk_id"] for p in passages[:2]]
    evidence = list(dict.fromkeys(e for e in evidence if e))
    supplied |= set(evidence)
    applicable = bool(sym and dom)
    only_item, only_cand = kinds(ic - cc, "domain"), kinds(cc - ic, "domain")
    result = {
        "applicable": applicable, "engine": "heuristic",
        "category": ("past_solution" if solutions else "recurring_problem"),
        "why": (f"Same mechanism: both report {_labels(sym)} in {_labels(dom)}." if applicable else
                f"Similar wording ({_labels(sym) if sym else 'few shared terms'}), but no shared technology or setting"
                f" — the other case is about {_labels(kinds(cc, 'domain'))}."),
        "differs": (f"Their setting adds {_labels(only_cand)}; yours adds {_labels(only_item)}." if (only_cand or only_item)
                    else "No difference in setting found in the text."),
        "what_done": " ".join(m["statement"] for m in solutions)[:1200] if applicable else "",
        "outcome": outcome[:600] if applicable else "",
        "evidence": evidence if applicable else [],
        "confidence": round(min(0.95, 0.45 + 0.1 * len(sym) + 0.1 * len(dom)), 2) if applicable else 0.2,
    }
    if llm.enabled():
        try:
            out = llm.chat_json("discovery", JUDGE_PROMPT.format(
                item=llm.as_document("new", item_text[:3000]),
                passages="\n".join(llm.as_document(p["chunk_id"], p["text"], p.get("title", "")) for p in passages)),
                scope_key=scope_key, max_tokens=600)
            cited = [e for e in (out.get("evidence") or []) if e in supplied]
            llm_applicable = bool(out.get("applicable")) and bool(cited)
            result.update({
                "applicable": llm_applicable, "engine": "llm",
                "why": str(out.get("why") or result["why"])[:800],
                "differs": str(out.get("differs") or result["differs"])[:800],
                "what_done": str(out.get("what_done") or (result["what_done"] if llm_applicable else ""))[:1200],
                "outcome": str(out.get("outcome") or (result["outcome"] if llm_applicable else ""))[:600],
                "evidence": cited, "confidence": float(out.get("confidence") or 0.5),
            })
        except (llm.LLMUnavailable, AttributeError, ValueError, TypeError):
            pass
    return result


def judge_idea_vs_record(item_text: str, rec: Dict[str, Any], scope: access.Scope) -> Optional[Dict[str, Any]]:
    ic = concept_tokens(item_text)
    shared = ic & set(rec["concepts"] or [])
    dom = kinds(shared, "domain")
    if not dom:
        return None
    applicable = len(dom) >= 2
    changed = cemetery.changed_since(scope, rec)
    differs = ("What changed since it stopped: " + " ".join(
        f"{c['statement']} ({c['title']}, {c['date']})" for c in changed)) if changed else \
        "No sourced change since it stopped was found — check the blocker before starting."
    evidence = [s["chunk_id"] for s in rec["sources"] or [] if s.get("chunk_id")] + [c["chunk_id"] for c in changed]
    return {
        "applicable": applicable, "engine": "heuristic", "category": "cemetery_warning",
        "why": (f"Your idea resembles “{rec['idea']}” ({rec['startup'] or 'hub'}, {rec['status']} {rec['stopped'] or ''}),"
                f" sharing {_labels(dom)}. It stopped because: {rec['why_stopped']}") if applicable else
               f"Only {_labels(dom)} in common with “{rec['idea']}”.",
        "differs": differs if applicable else "",
        "what_done": rec["tried"] if applicable else "", "outcome": rec["why_stopped"] if applicable else "",
        "evidence": [e for e in evidence if e] if applicable else [],
        "confidence": round(min(0.9, 0.4 + 0.15 * len(dom)), 2) if applicable else 0.25,
        "contact": rec["contact"], "changed_since": changed,
    }


def judge_lesson(item_text: str, lesson: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    shared = concept_tokens(item_text) & concept_tokens(f"{lesson['text']} {lesson['context']}")
    if len(shared) < 2:
        return None
    return {"applicable": True, "engine": "heuristic", "category": "unused_lesson",
            "why": f"A published lesson about {_labels(shared)}: {lesson['text']}", "differs": "",
            "what_done": "", "outcome": "", "evidence": [], "confidence": round(min(0.8, 0.3 + 0.15 * len(shared)), 2),
            "contact": lesson["owner"]}


# ---- running ---------------------------------------------------------------

def find(scope: access.Scope, item_text: str, kind: str, item_startup: Optional[str],
         exclude_docs: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Judge candidates for one item in one access scope. Returns every verdict (applicable or not)."""
    s = {**{"ppr_damping": setting("ppr_damping"), "passage_node_weight": setting("passage_node_weight"),
            "linking_top_k": setting("linking_top_k")}}
    out: List[Dict[str, Any]] = []
    if kind == "issue":
        res = retrieval.search(scope, item_text, top_k=int(setting("discovery_candidates")) * 2,
                               exclude_startup=item_startup, exclude_docs=exclude_docs or [], settings=s)
        by_doc: Dict[str, List[Dict]] = {}
        for h in res.hits:
            by_doc.setdefault(h.row["document_id"], []).append(h.public())
        problem_docs = {r["document_id"] for r in db.rows(db.select(db.memories.c.document_id).where(
            db.and_(db.memories.c.document_id.in_(list(by_doc)), db.memories.c.kind.in_(["issue", "solution"]))))}
        # Only records of a problem (an issue or a fix) are judged; a kickoff or update that merely
        # mentions sensors is not "the same problem seen before".
        eligible = [(d, p) for d, p in by_doc.items() if d in problem_docs]
        for doc_id, passages in eligible[: int(setting("discovery_candidates"))]:
            doc = db.one(db.select(db.documents).where(db.documents.c.id == doc_id))
            v = judge_issue(item_text, doc, passages, scope.key)
            v.update({"match_type": "memory", "match_id": doc_id, "score": passages[0]["score"],
                      "contact": _contact(doc), "match_title": doc["title"], "match_startup": doc["startup"],
                      "match_date": doc["doc_date"]})
            out.append(v)
    if kind == "idea":
        for rec in cemetery.records(scope):
            if item_startup and rec["startup"] == item_startup:
                continue
            v = judge_idea_vs_record(item_text, rec, scope)
            if v:
                v.update({"match_type": "cemetery", "match_id": rec["id"], "score": v["confidence"],
                          "match_title": rec["idea"], "match_startup": rec["startup"], "match_date": rec["stopped"]})
                out.append(v)
    for lesson in cemetery.lessons(scope):
        if lesson["status"] != "published":
            continue
        v = judge_lesson(item_text, lesson)
        if v:
            v.update({"match_type": "lesson", "match_id": lesson["id"], "score": v["confidence"],
                      "match_title": lesson["text"][:120], "match_startup": lesson["startup"],
                      "match_date": lesson["created_at"][:10]})
            out.append(v)
    out.sort(key=lambda v: (not v["applicable"], -v["confidence"]))
    return out


def recipients_for(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    users = db.rows(db.select(db.users).where(db.users.c.active == True))  # noqa: E712
    out = []
    for u in users:
        is_owner = u["username"] == doc["owner"]
        is_mentor = u["role"] == "mentor" and doc["startup"] and doc["startup"] in (u["startups"] or [])
        if is_owner or is_mentor:
            try:
                access.document(access.scope_of(u), doc["id"])
            except HTTPException:
                continue
            out.append(u)
    return out


def run_for_document(doc_id: str, user: str = "system") -> Dict[str, int]:
    doc = db.one(db.select(db.documents).where(db.documents.c.id == doc_id))
    items = db.rows(db.select(db.memories).where(db.and_(db.memories.c.document_id == doc_id,
                                                         db.memories.c.kind.in_(TRIGGER_KINDS))))
    if not doc or not items:
        return {"items": 0, "applicable": 0}
    text = _doc_text(doc_id)
    made = {"items": len(items), "applicable": 0, "rejected": 0}
    with tracked("discovery", f"Discovery · {doc['title']}", user, params={"document": doc_id}) as run:
        for item in {i["kind"]: i for i in reversed(items)}.values():  # one run per kind of item
            for u in recipients_for(doc):
                scope = access.scope_of(u)
                with run.step(f"judge · {item['kind']} · {u['username']}") as st:
                    verdicts = find(scope, text, item["kind"], doc["startup"], exclude_docs=[doc_id])
                    for v in verdicts:
                        if db.one(db.select(db.discoveries.c.id).where(db.and_(
                                db.discoveries.c.item_id == item["id"], db.discoveries.c.match_id == v["match_id"],
                                db.discoveries.c.recipient == u["username"]))):
                            continue
                        rec = {"id": db.new_id(), "item_id": item["id"], "match_type": v["match_type"],
                               "match_id": v["match_id"], "category": v["category"],
                               "verdict": "applicable" if v["applicable"] else "not_applicable",
                               "score": float(v.get("score") or 0), "confidence": float(v["confidence"]),
                               "why": v["why"], "differs": v["differs"], "what_done": v["what_done"],
                               "outcome": v["outcome"], "evidence": v["evidence"], "contact": v.get("contact", ""),
                               "engine": v["engine"], "recipient": u["username"], "created_at": db.iso(),
                               "run_id": run.id}
                        db.insert_row(db.discoveries, rec)
                        if v["applicable"]:
                            made["applicable"] += 1
                            notify(u["username"], "discovery", _title(v), v["why"][:300],
                                   f"/discover?item={item['id']}", rec["id"])
                        else:
                            made["rejected"] += 1
                    st["counts"] = {"candidates": len(verdicts)}
        run.log_metrics({"applicable": made["applicable"], "rejected": made["rejected"]})
    return made


def _title(v: Dict[str, Any]) -> str:
    return {"past_solution": f"Solved before: {v['match_title']}",
            "recurring_problem": f"Seen before: {v['match_title']}",
            "cemetery_warning": f"Tried before: {v['match_title']}",
            "unused_lesson": "A hub lesson applies"}.get(v["category"], v["match_title"])[:300]


def notify(username: str, kind: str, title: str, body: str, link: str = "", ref_id: Optional[str] = None) -> None:
    db.insert_row(db.notifications, {"id": db.new_id(), "username": username, "kind": kind, "title": title,
                                     "body": body, "link": link, "ref_id": ref_id, "created_at": db.iso(),
                                     "read": False})


# ---- reads -------------------------------------------------------------------

def _match_visible(scope: access.Scope, d: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        if d["match_type"] == "memory":
            doc = access.document(scope, d["match_id"], ready_only=True)
            return {"title": doc["title"], "startup": doc["startup"], "date": doc["doc_date"], "document_id": doc["id"]}
        if d["match_type"] == "cemetery":
            rec = cemetery.record(scope, d["match_id"])
            if rec["state"] != "published":
                return None
            return {"title": rec["idea"], "startup": rec["startup"], "date": rec["stopped"], "record": rec}
        les = db.one(db.select(db.lessons).where(db.and_(db.lessons.c.id == d["match_id"],
                                                         access.lessons_clause(scope))))
        return {"title": les["text"][:120], "startup": les["startup"], "date": les["created_at"][:10]} if les else None
    except HTTPException:
        return None


def for_user(user: Dict[str, Any], verdict: Optional[str] = "applicable", item_id: Optional[str] = None) -> List[Dict]:
    scope = access.scope_of(user)
    stmt = db.select(db.discoveries).order_by(db.discoveries.c.created_at.desc())
    if not scope.all_access:
        stmt = stmt.where(db.discoveries.c.recipient == user["username"])
    if verdict:
        stmt = stmt.where(db.discoveries.c.verdict == verdict)
    if item_id:
        stmt = stmt.where(db.discoveries.c.item_id == item_id)
    out, seen = [], set()
    visible_items = {m["id"]: m for m in access.memories(scope, where=[db.memories.c.kind.in_(TRIGGER_KINDS)])}
    for d in db.rows(stmt):
        item = visible_items.get(d["item_id"])
        match = _match_visible(scope, d)
        if not item or not match:
            continue
        key = (d["item_id"], d["match_id"]) if scope.all_access else d["id"]
        if key in seen:
            continue
        seen.add(key)
        ev = []
        for cid in d["evidence"] or []:
            try:
                c = access.chunk(scope, cid)
                ev.append({"chunk_id": cid, "section": c["section"], "text": c["text"][:600],
                           "document_id": c["document_id"]})
            except HTTPException:
                continue
        item_doc = db.one(db.select(db.documents.c.title, db.documents.c.startup).where(
            db.documents.c.id == item["document_id"])) or {}
        out.append({**d, "evidence": ev, "match": match,
                    "item": {"id": item["id"], "kind": item["kind"], "statement": item["statement"],
                             "document_id": item["document_id"], "title": item_doc.get("title"),
                             "startup": item_doc.get("startup")}})
    return out


def feedback(user: Dict[str, Any], discovery_id: str, value: str) -> Dict[str, Any]:
    if value not in ("useful", "not_useful"):
        raise HTTPException(400, "feedback must be useful or not_useful")
    d = db.one(db.select(db.discoveries).where(db.discoveries.c.id == discovery_id))
    if not d or (d["recipient"] != user["username"] and user["role"] not in ("manager", "admin")):
        raise HTTPException(404, "Not found.")
    db.execute(db.update(db.discoveries).where(db.discoveries.c.id == discovery_id).values(
        feedback=value, feedback_by=user["username"]))
    audit_event(user["username"], user["role"], "discovery.feedback", discovery_id, d["feedback"], value)
    return {"id": discovery_id, "feedback": value}


def check_text(user: Dict[str, Any], text: str, kind: str) -> List[Dict[str, Any]]:
    """“Has anyone seen this?” — judge a typed description without storing anything."""
    if kind not in TRIGGER_KINDS:
        raise HTTPException(400, "kind must be issue or idea")
    if len(text.strip()) < 20:
        raise HTTPException(400, "Describe the problem or idea in at least 20 characters.")
    scope = access.scope_of(user)
    own = (user.get("startups") or [None])[0] if user["role"] == "founder" else None
    verdicts = find(scope, text, kind, own)
    for v in verdicts:
        v["evidence"] = [{"chunk_id": cid, **{k: access.chunk(scope, cid)[k] for k in ("section", "text", "document_id")}}
                         for cid in v["evidence"] if _chunk_ok(scope, cid)]
    return verdicts


def _chunk_ok(scope: access.Scope, cid: str) -> bool:
    try:
        access.chunk(scope, cid)
        return True
    except HTTPException:
        return False


__all__ = ["run_for_document", "for_user", "feedback", "check_text", "find", "notify", "public_user"]
