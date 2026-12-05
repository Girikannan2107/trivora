"""Organisational memory: how knowledge units relate over time.

* **Linking** (after every upload) — compares the new document's units with older ones of the same
  startup and proposes, never applies:
    - ``supersede``: a newer decision says it replaces / switches from an older one that names the
      same partner, product or technology;
    - ``contradiction``: two records give different numbers for the same quantity
      ("120 kirana stores" vs "80 kirana stores") or different dates for the same event (launch).
  With an LLM configured the candidate pair is also judged by the model; the heuristic remains the
  fallback. A person confirms every proposal in the Review Inbox.
* **Timeline** — units of a startup in valid-time order, with their status and links.
* **As of** — what was believed true on a given date (``valid_from <= d < invalid_at``).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException

from . import access, db, llm, review, rules
from .concepts import label
from .governance import audit_event, setting
from .retrieval import content_terms

REPLACE_CUES = r"\b(replaces?|replacing|switch(?:ing|ed)? from|instead of|no longer|moving away from|supersedes?)\b"
GENERIC = {"decision", "decided", "will", "week", "weeks", "month", "pilot", "plan", "status", "update", "sample", "data",
           "fictional", "2025", "2026", "2027"}


def _proper_nouns(text: str) -> Set[str]:
    found = set(re.findall(r"\b([A-Z][a-z]+[A-Z]?[A-Za-z]*)\b", text))
    return {w.lower() for w in found if w.lower() not in {"we", "the", "our", "this", "decision", "why", "who", "status",
                                                          "decided", "integration", "pilot", "board"}}


def _quantities(text: str) -> Dict[str, List[Tuple[float, Set[str]]]]:
    """unit -> [(number, context terms of its clause)], e.g. {"store": [(120.0, {"kirana", "coimbatore"})]}.
    Digits only, so "ten weeks" is never compared."""
    out: Dict[str, List[Tuple[float, Set[str]]]] = {}
    for clause in re.split(r"[.;,:]\s|\band\b", text.lower()):
        for m in re.finditer(r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)\s*(%|(?:[a-z]+\s)?[a-z]{3,})", clause):
            num, unit = m.group(1).replace(",", ""), m.group(2).split()[-1]
            if unit in ("am", "pm", "january", "february", "march", "april", "may", "june", "july", "august",
                        "september", "october", "november", "december"):
                continue
            unit = unit[:-1] if unit.endswith("s") and len(unit) > 3 else unit
            ctx = {t for t in content_terms(clause) if not re.match(r"^[\d.,]+$", t)} - GENERIC - {unit, unit + "s"}
            out.setdefault(unit, []).append((float(num), ctx))
    return out


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 0.02 * max(abs(a), abs(b), 1.0)


MEASURE_CUES = r"\b(rose|fell|increased|decreased|grew|dropped|improved|target|goal|reach|aim)\b|\bfrom \d[\d.,]*%? to \d"


def _event_dates(text: str) -> Dict[str, Set[str]]:
    from .extract import MONTHS

    out: Dict[str, Set[str]] = {}
    low = text.lower()
    for m in re.finditer(r"\b(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(20\d\d)\b", low):
        window = low[max(0, m.start() - 60): m.start()]
        for ev in ("launch", "start", "deadline", "demo day", "go-live", "go live", "pilot"):
            if ev in window:
                out.setdefault(ev, set()).add(m.group(0))
                break
    return out


def contradiction(a: str, b: str) -> Optional[str]:
    shared_terms = (set(content_terms(a)) & set(content_terms(b))) - GENERIC
    if len(shared_terms) < 2:
        return None
    if re.search(MEASURE_CUES, a, re.I) or re.search(MEASURE_CUES, b, re.I):
        return None
    qa, qb = _quantities(a), _quantities(b)
    reasons = []
    for unit in set(qa) & set(qb):
        pairs = [(x, y) for x, cx in qa[unit] for y, cy in qb[unit] if cx & cy]
        if pairs and not any(_close(x, y) for x, y in pairs):
            fmt = lambda v: f"{v:g}"  # noqa: E731
            reasons.append(f"{unit}: {', '.join(fmt(x) for x, _ in pairs[:1])} vs {', '.join(fmt(y) for _, y in pairs[:1])}")
    da, dbb = _event_dates(a), _event_dates(b)
    for ev in set(da) & set(dbb):
        if not (da[ev] & dbb[ev]):
            reasons.append(f"{ev} date: {', '.join(sorted(da[ev]))} vs {', '.join(sorted(dbb[ev]))}")
    return "; ".join(reasons) or None


def supersedes(new: Dict[str, Any], old: Dict[str, Any]) -> Optional[Tuple[float, str]]:
    new_text = f"{new['statement']} {new.get('why') or ''}"
    old_text = f"{old['statement']} {old.get('why') or ''} {old.get('alternatives') or ''}"
    shared = _proper_nouns(new_text) & _proper_nouns(old_text)
    terms_new, terms_old = set(content_terms(new_text)) - GENERIC, set(content_terms(old_text)) - GENERIC
    overlap = len(terms_new & terms_old) / max(1, min(len(terms_new), len(terms_old)))
    cue = re.search(REPLACE_CUES, new_text, re.I)
    if cue and (shared or overlap >= float(setting("supersede_similarity"))):
        names = ", ".join(sorted(s.title() for s in shared)) or "the same subject"
        return (min(1.0, 0.6 + overlap), f"The newer decision says “{cue.group(0)}” and concerns {names}; "
                                         f"the older decision is about {names} too.")
    return None


JUDGE_PROMPT = """Two records from the same startup are below. Decide how the NEWER record relates to the OLDER one.
Answer "supersedes" only if the newer record replaces or reverses the older decision; "contradicts" only if they state
different values for the same fact and neither says it replaces the other; otherwise "none".
Return {{"relation": "supersedes"|"contradicts"|"none", "reason": "<one sentence quoting both>"}}.

OLDER
{older}

NEWER
{newer}"""


def _llm_relation(new: Dict, old: Dict) -> Optional[Tuple[str, str]]:
    if not llm.enabled():
        return None
    try:
        out = llm.chat_json("link", JUDGE_PROMPT.format(
            older=llm.as_document(old["id"], old["statement"] + (" Why: " + old["why"] if old.get("why") else "")),
            newer=llm.as_document(new["id"], new["statement"] + (" Why: " + new["why"] if new.get("why") else ""))),
            max_tokens=200)
        rel = str(out.get("relation", "none"))
        return (rel, str(out.get("reason", ""))[:500]) if rel in ("supersedes", "contradicts", "none") else None
    except llm.LLMUnavailable:
        return None


def link_document(doc_id: str, run_id: Optional[str] = None) -> Dict[str, int]:
    """Propose supersede / contradiction links between the new document's units and older ones."""
    new_units = db.rows(db.select(db.memories).where(db.memories.c.document_id == doc_id))
    if not new_units:
        return {"supersede": 0, "contradiction": 0}
    startup = new_units[0]["startup"]
    older = db.rows(db.select(db.memories).where(db.and_(
        db.memories.c.document_id != doc_id,
        db.memories.c.startup == startup if startup else db.memories.c.startup.is_(None),
        db.memories.c.status.in_(["active", "contested"]))))
    made = {"supersede": 0, "contradiction": 0}
    for n in new_units:
        for o in older:
            newer, old = (n, o) if (n["valid_from"] or "") >= (o["valid_from"] or "") else (o, n)
            if newer["kind"] == "decision" and old["kind"] == "decision" and not rules.check_link("supersede", newer, old):
                hit = supersedes(newer, old)
                if hit:
                    judged = _llm_relation(newer, old)
                    if judged and judged[0] == "none":
                        continue
                    review.create("supersede", newer["id"], old["id"], (judged[1] if judged else "") or hit[1],
                                  hit[0], engine="llm" if judged else "heuristic", run_id=run_id)
                    made["supersede"] += 1
                    continue
            if not rules.check_link("contradiction", newer, old):
                why = contradiction(newer["statement"], old["statement"])
                if why and not re.search(REPLACE_CUES, newer["statement"], re.I):
                    judged = _llm_relation(newer, old)
                    if judged and judged[0] == "none":
                        continue
                    review.create("contradiction", newer["id"], old["id"],
                                  f"The records disagree — {why}." + (f" {judged[1]}" if judged else ""), 0.7,
                                  payload={"difference": why}, engine="llm" if judged else "heuristic",
                                  run_id=run_id)
                    made["contradiction"] += 1
    return made


# ---- reads -------------------------------------------------------------------

def _with_docs(scope: access.Scope, mems: List[Dict]) -> List[Dict]:
    ids = list({m["document_id"] for m in mems})
    docs = {d["id"]: d for d in access.documents(scope, where=[db.documents.c.id.in_(ids)],
                                                 columns=[db.documents.c.id, db.documents.c.title,
                                                          db.documents.c.doc_date, db.documents.c.visibility])}
    return [{**m, "document": docs.get(m["document_id"])} for m in mems if m["document_id"] in docs]


def timeline(scope: access.Scope, startup: Optional[str] = None, kind: Optional[str] = None,
             as_of: Optional[str] = None) -> Dict[str, Any]:
    where = []
    if startup == "__hub__":
        where.append(db.memories.c.startup.is_(None))
    elif startup:
        where.append(db.memories.c.startup == startup)
    if kind:
        where.append(db.memories.c.kind == kind)
    mems = access.memories(scope, where=where)
    edges = access.edges(scope)
    by_src: Dict[str, List[Dict]] = {}
    by_tgt: Dict[str, List[Dict]] = {}
    for e in edges:
        by_src.setdefault(e["source_id"], []).append(e)
        by_tgt.setdefault(e["target_id"], []).append(e)
    out = []
    for m in _with_docs(scope, mems):
        if as_of:
            if m["valid_from"] and m["valid_from"] > as_of:
                continue
            m = dict(m)
            m["status_as_of"] = ("superseded" if m["invalid_at"] and m["invalid_at"] <= as_of
                                 else ("active" if m["status"] == "superseded" else m["status"]))
        m["links_out"] = by_src.get(m["id"], [])
        m["links_in"] = by_tgt.get(m["id"], [])
        m["concept_labels"] = [label(c) for c in (m.get("concepts") or [])]
        out.append(m)
    out.sort(key=lambda x: (x["valid_from"] or "9999", x["recorded_at"]))
    return {"items": out, "as_of": as_of, "startup": startup}


def facts_as_of(scope: access.Scope, as_of: str, startup: Optional[str] = None) -> List[Dict[str, Any]]:
    items = timeline(scope, startup, as_of=as_of)["items"]
    return [m for m in items if m["status_as_of"] in ("active", "contested") and m["status"] != "revoked"
            and m["kind"] in ("decision", "fact", "change")]


def contradictions(scope: access.Scope) -> List[Dict[str, Any]]:
    out = []
    for e in access.edges(scope, where=[db.edges.c.relation == "contradicts"]):
        a, b = access.memory(scope, e["source_id"]), access.memory(scope, e["target_id"])
        out.append({"edge": e, "newer": _with_docs(scope, [a])[0], "older": _with_docs(scope, [b])[0],
                    "resolved": a["status"] != "contested" and b["status"] != "contested"})
    return out


def resolve_contradiction(scope: access.Scope, edge_id: str, keep_id: str, user: Dict[str, Any], note: str = "") -> Dict:
    if user["role"] not in review.REVIEWER_ROLES:
        raise HTTPException(403, "Only the programme manager resolves contradictions.")
    e = db.one(db.select(db.edges).where(db.and_(db.edges.c.id == edge_id, db.edges.c.relation == "contradicts")))
    if not e or keep_id not in (e["source_id"], e["target_id"]):
        raise HTTPException(404, "Not found.")
    drop = e["target_id"] if keep_id == e["source_id"] else e["source_id"]
    kept = access.memory(scope, keep_id)
    db.execute(db.update(db.memories).where(db.memories.c.id == keep_id).values(status="active", verified=True))
    db.execute(db.update(db.memories).where(db.memories.c.id == drop).values(
        status="superseded", invalid_at=kept["valid_from"] or db.iso()[:10]))
    db.insert_row(db.edges, {"id": db.new_id(), "source_id": keep_id, "target_id": drop, "relation": "supersedes",
                             "reasoning": note or "Contradiction resolved by the programme manager.",
                             "created_by": user["username"], "created_at": db.iso(), "proposal_id": e["proposal_id"]})
    audit_event(user["username"], user["role"], "memory.resolve_contradiction", edge_id, "contested", f"kept {keep_id}")
    from . import retrieval

    retrieval.invalidate()
    return {"kept": keep_id, "superseded": drop}


def decision_history(scope: access.Scope, memory_id: str) -> List[Dict[str, Any]]:
    """The chain of decisions linked by ``supersedes`` that this one belongs to, oldest first."""
    m = access.memory(scope, memory_id)
    edges = access.edges(scope, where=[db.edges.c.relation == "supersedes"])
    nxt = {e["target_id"]: e["source_id"] for e in edges}
    prev = {e["source_id"]: e["target_id"] for e in edges}
    start = m["id"]
    seen = {start}
    while start in prev and prev[start] not in seen:
        start = prev[start]
        seen.add(start)
    chain, cur = [], start
    while cur:
        chain.append(access.memory(scope, cur))
        cur = nxt.get(cur) if nxt.get(cur) not in {c["id"] for c in chain} else None
    return _with_docs(scope, chain)
