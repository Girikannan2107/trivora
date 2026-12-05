"""F1–F5 on the shared knowledge layer, with routing and one output envelope.

* F1 Déjà Vu radar — ambient, on a draft: past problems with the same mechanism and what fixed them.
* F2a Guardrail — on a draft: reused superseded values, contradictions of current truth, silent reversals.
* F2b Decision autopsy — on "why / what changed / history" questions: context → alternatives →
  trade-offs → what happened → verdict → lesson, justified only by later cited documents.
* F3 Bus factor — active people per system / policy, departed only from explicit text.
* F4 Extraction report — what an upload added to the layer (see :mod:`app.layer`).
* F5 Time machine — a topic's claims in effective-date order, grouped in phases, with a snapshot.

Existing features are never changed: when an existing feature applies (Ask Echo), its output is
returned unchanged in ``existing_feature_output`` and the new output is attached beside it.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from . import access, db, layer, retrieval
from .concepts import concept_tokens, kinds
from .extract import technologies

PASS, POSSIBLE = 0.85, 0.60
NOT_FOUND = "not found in knowledge base"


# ---- envelope + self-check -----------------------------------------------------------------

def envelope(mode: str, summary: str, items: List[Dict[str, Any]], existing: Any = None,
             warnings: Optional[List[str]] = None, not_found: Optional[List[str]] = None,
             data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Section 9 envelope. Self-check: every item needs a filename + date citation; items below 0.60 are
    dropped; 0.60–0.84 are labelled "possible"."""
    kept, dropped = [], 0
    for it in items:
        ev = [e for e in it.get("evidence", []) if e.get("filename") and e.get("date")]
        conf = float(it.get("confidence", 0))
        if not ev or conf < POSSIBLE:
            dropped += 1
            continue
        it["evidence"] = ev
        it["confidence"] = round(conf, 2)
        it["label"] = "fact" if conf >= PASS else "possible"
        it.setdefault("implicit", False)
        kept.append(it)
    out = {"mode": mode, "summary": summary, "items": kept, "existing_feature_output": existing,
           "warnings": list(warnings or []), "not_found": list(not_found or []), "today": date.today().isoformat()}
    if data is not None:
        out["data"] = data
    if dropped:
        out["self_check"] = f"{dropped} item(s) withheld: no citation or confidence below {POSSIBLE:.2f}."
    return out


def _doc(doc_id: str) -> Dict[str, Any]:
    return db.one(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.filename,
                            db.documents.c.doc_date).where(db.documents.c.id == doc_id)) or {}


def _ago(d: str) -> str:
    try:
        days = (date.today() - date.fromisoformat(d[:10])).days
    except ValueError:
        return "date unknown"
    if days < 0:
        return "in the future"
    if days < 45:
        return f"{days} days ago"
    if days < 540:
        return f"about {round(days / 30.4)} months ago"
    return f"about {days / 365:.1f} years ago"


# ---- F4: extraction report ---------------------------------------------------------------------

def extraction_report(doc_id: str) -> Dict[str, Any]:
    """Run F4 for one document (called by the pipeline). Returns counts and a one-line summary."""
    res = layer.extract_document(doc_id)
    rows = res.get("claims", [])
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    counts["supersessions"] = len(res.get("supersessions", []))
    counts["missed_actions"] = len(res.get("missed", []))
    summary = ", ".join(f"{v} {k}" for k, v in counts.items() if v) or "no claims"
    return {"counts": counts, "summary": summary}


def document_report(user: Dict[str, Any], doc_id: str) -> Dict[str, Any]:
    """F4 envelope for a document the caller can read, built from the layer (scoped)."""
    scope = access.scope_of(user)
    doc = access.document(scope, doc_id)
    rows = layer.claims(scope, where=[db.claims.c.document_id == doc_id])
    by_id = {r["id"]: r for r in layer.claims(scope)}
    items: List[Dict[str, Any]] = []
    for r in rows:
        if r["kind"] in ("fact",):
            continue
        label = {"decision": "Decision", "action": "Action", "rule": "Rule", "risk": "Risk", "dependency": "Dependency",
                 "root_cause": "Root cause", "resolution": "Resolution", "lesson": "Lesson"}.get(r["kind"], r["kind"])
        text = f"{label}: {r['text']}"
        if r["kind"] == "action":
            text += f" — owner: {r['owner'] or NOT_FOUND}; due: {r['due_date'] or NOT_FOUND}; status: {r['status']}"
        if r["effective_date"] and r["kind"] in ("decision", "rule"):
            text += f" (effective {r['effective_date']})"
        for old_id in r["supersedes"] or []:
            old = by_id.get(old_id)
            if old:
                text += (f" Supersedes “{old['text'][:120]}” ({old['filename']}, {old['date']})"
                         + (" — implicit supersession." if r["implicit"] else " — explicit."))
        if r["refs"]:
            text += f" Cites {', '.join(r['refs'])}."
        items.append({"claim": text, "kind": r["kind"], "confidence": r["confidence"],
                      "evidence": [layer.claim_evidence(r)], "implicit": bool(r["implicit"]), "claim_id": r["id"]})
    # actions elsewhere that this document shows were missed
    for a in layer.claims(scope, where=[db.claims.c.status_doc == doc_id, db.claims.c.kind == "action"]):
        if a["status"] != "missed":
            continue
        items.append({"claim": f"Missed action: {a['owner'] or NOT_FOUND} — {a['text']} (due {a['due_date']}). "
                               f"{a['status_reason']}", "kind": "missed_action", "confidence": a["confidence"],
                      "evidence": [layer.claim_evidence(a), layer.evidence(doc, a["status_reason"].split("consequence: ")[-1])],
                      "implicit": False, "claim_id": a["id"]})
    # E3 (existing conflict engine) results on this document, unchanged
    mem_ids = [m["id"] for m in access.memories(scope, where=[db.memories.c.document_id == doc_id])]
    e3 = []
    if mem_ids:
        for p in db.rows(db.select(db.proposals).where(db.and_(
                db.proposals.c.kind.in_(["supersede", "contradiction"]),
                db.or_(db.proposals.c.source_id.in_(mem_ids), db.proposals.c.target_id.in_(mem_ids))))):
            e3.append({"kind": p["kind"], "state": p["state"], "reasoning": p["reasoning"], "ref": p["ref"]})
    touched_units = {e["to_id"] for e in layer.edges_visible(scope, "depends_on") if e["source_doc"] == doc_id} | {
        e["from_id"] for e in layer.edges_visible(scope, "owned_by") if e["source_doc"] == doc_id}
    bf = [u for u in bus_factor_rows(scope) if u["unit_id"] in touched_units]
    n_act = sum(1 for i in items if i["kind"] == "action")
    n_missed = sum(1 for i in items if i["kind"] == "missed_action")
    summary = (f"{doc['title']}: {len(items)} claims extracted ({n_act} actions"
               + (f", {n_missed} earlier action(s) now missed" if n_missed else "") + ").")
    return envelope("F4", summary, items, existing={"e3_conflict_check": e3},
                    data={"bus_factor": bf, "document_id": doc_id})


# ---- F1: Déjà Vu radar -------------------------------------------------------------------------

_radar_state: Dict[Tuple[str, str], Dict[str, Any]] = {}
_radar_lock = threading.Lock()
ALERT_INTERVAL_S, MAX_VISIBLE = 10.0, 3
RADAR_IDLE_S, RADAR_MAX_SESSIONS = 12 * 3600, 5000


def _radar_session(user: Dict[str, Any], session_id: str) -> Dict[str, Any]:
    """Per-session throttle and dismissals. Caller holds _radar_lock. Idle sessions are dropped so a
    long-running server does not grow without limit (each browser tab opens a new session)."""
    now = time.time()
    if len(_radar_state) >= RADAR_MAX_SESSIONS:
        for k in [k for k, v in _radar_state.items() if now - v["seen"] > RADAR_IDLE_S]:
            del _radar_state[k]
        while len(_radar_state) >= RADAR_MAX_SESSIONS:  # still full: drop the least recently used
            del _radar_state[min(_radar_state, key=lambda k: _radar_state[k]["seen"])]
    st = _radar_state.setdefault((user["username"], (session_id or "default")[:64]),
                                 {"last": 0.0, "dismissed": set(), "seen": now})
    st["seen"] = now
    return st


def dismiss(user: Dict[str, Any], session_id: str, claim_id: str) -> Dict[str, Any]:
    with _radar_lock:
        st = _radar_session(user, session_id)
        st["dismissed"].add(claim_id)
        return {"dismissed": sorted(st["dismissed"])}


def signature(text: str) -> Dict[str, Any]:
    c = concept_tokens(text)
    act = re.search(r"\b(add(?:ing)?|retry|retries|switch(?:ing)?|use|using|replace|build(?:ing)?|launch(?:ing)?|"
                    r"migrat\w+|introduc\w+|remove|drop(?:ping)?)\b[^.]{0,60}", text, re.I)
    return {"symptom": sorted(kinds(c, "symptom")), "component": sorted(kinds(c, "domain")),
            "technology": technologies(text), "action_being_proposed": act.group(0).strip() if act else ""}


def deja_vu(scope: access.Scope, user: Dict[str, Any], text: str) -> List[Dict[str, Any]]:
    from . import discovery

    sig = signature(text)
    own = (user.get("startups") or [None])[0] if user["role"] == "founder" else None
    items = []
    draft_terms = set(retrieval.content_terms(text))
    for v in discovery.find(scope, text, "issue", own):  # read-only use of the matcher behind E1
        if not v["applicable"] or v.get("match_type") != "memory":
            continue
        doc_id = v["match_id"]
        mems = access.memories(scope, where=[db.memories.c.document_id == doc_id])
        fixes = [m for m in mems if m["kind"] == "solution"]
        if not fixes or any(m["status"] == "superseded" for m in fixes):
            continue  # alert only on a fix that still stands
        issue = next((m for m in mems if m["kind"] == "issue"), None)
        lesson = next((m for m in mems if m["kind"] == "lesson"), None)
        comp = draft_terms & set(retrieval.content_terms(" ".join(m["statement"] + " " + (m["why"] or "")
                                                                for m in mems)))
        comp = {t for t in comp if len(t) > 3}
        similarity = min(0.97, float(v["confidence"]) + 0.03 * min(5, len(comp)))
        if similarity < 0.80:
            continue
        d = _doc(doc_id)
        parts = [f"{d['title']} ({d['doc_date']}, {_ago(d['doc_date'] or '')})"]
        if issue:
            parts.append(f"Problem: {issue['statement']}")
        parts.append(f"Fix: {' '.join(m['statement'] for m in fixes)}")
        if lesson:
            parts.append(f"Lesson: {lesson['statement']}")
        ev = [layer.evidence(d, m["statement"]) for m in ([issue] if issue else []) + fixes + ([lesson] if lesson else [])]
        items.append({"feature": "F1", "claim": " ".join(parts), "confidence": similarity, "evidence": ev,
                      "implicit": False, "claim_id": fixes[0]["id"], "why_match": v["why"],
                      "shared_components": sorted(comp)[:8], "how_long_ago": _ago(d["doc_date"] or "")})
    return items


# ---- F2a: guardrail -----------------------------------------------------------------------------

REVERSAL = re.compile(r"\b(switch(?:ing)? back|go(?:ing)? back to|revert(?:ing)?|instead of|move away from|stop using|"
                      r"drop(?:ping)?|replac\w+)\b", re.I)
DRAFT_RULE = re.compile(r"\b(will|shall|we.ll|going to|decided|decision|switch|use|adopt|choose|limit|policy|rule|may|must|can|"
                        r"approve|only|up to|integrat\w+|build on)\b", re.I)


def guardrail(scope: access.Scope, text: str) -> List[Dict[str, Any]]:
    rows = layer.claims(scope)
    cur_ids = {r["id"] for r in layer.current(rows)}
    by_id = {r["id"]: r for r in rows}
    items: List[Dict[str, Any]] = []
    for s in re.split(r"(?<=[.!?])\s+", text.strip()):
        if len(s.split()) < 4 or not DRAFT_RULE.search(s):
            continue
        val, unit = layer.value_of(s)
        subj = layer.subject_terms(s)
        if val is not None:
            cands = [r for r in rows if r["value"] is not None and r["unit"] == unit
                     and layer.jaccard(subj, set(r["subject"].split())) >= 0.4]
            current = sorted([r for r in cands if r["id"] in cur_ids], key=lambda r: r["effective_date"] or "",
                             reverse=True)
            old_same = [r for r in cands if r["id"] not in cur_ids and r["value"] == val]
            if current and current[0]["value"] != val:
                cur = current[0]
                ev = [layer.claim_evidence(cur)]
                if old_same:
                    old = old_same[0]
                    ev.append(layer.claim_evidence(old))
                    msg = (f"Outdated. The value became {unit} {cur['value']:,.0f} on {cur['effective_date']} "
                           f"({cur['filename']}, {cur['date']}). {old['filename']} ({old['date']}) still says "
                           f"{unit} {old['value']:,.0f}" + (" but was never formally updated — implicit supersession."
                                                            if cur["implicit"] else "."))
                    conf = cur["confidence"] if cur["supersedes"] else 0.8
                    items.append({"feature": "F2a", "type": "reuses_superseded_value", "claim": msg, "confidence": conf,
                                  "evidence": ev, "implicit": bool(cur["implicit"]), "claim_id": cur["id"]})
                else:
                    items.append({"feature": "F2a", "type": "contradicts_current", "claim":
                                  f"Conflicts with the current rule ({cur['filename']}, {cur['date']}): {cur['text']}",
                                  "confidence": 0.75, "evidence": ev, "implicit": False, "claim_id": cur["id"]})
        # decisions: reuse of a superseded decision, or reversal of a current one without citing it
        for r in rows:
            if r["kind"] != "decision":
                continue
            sim = layer.jaccard(subj, layer.subject_terms(r["text"]))
            if r["id"] not in cur_ids and sim >= 0.3:
                new = by_id.get(r["superseded_by"] or "")
                if not new:
                    continue
                items.append({"feature": "F2a", "type": "reuses_superseded_decision", "claim":
                              f"This repeats a decision that was replaced: “{r['text']}” ({r['filename']}, {r['date']}) "
                              f"was superseded on {new['effective_date'] or new['date']} by “{new['text']}” "
                              f"({new['filename']}, {new['date']}).",
                              "confidence": 0.9 if sim >= 0.45 else 0.7,
                              "evidence": [layer.claim_evidence(r), layer.claim_evidence(new)], "implicit": False,
                              "claim_id": r["id"]})
            elif r["id"] in cur_ids and sim >= 0.3 and REVERSAL.search(s) and not (
                    r["title"] and r["title"].lower() in text.lower()) and not any(x in text for x in r["refs"] or []):
                items.append({"feature": "F2a", "type": "reverses_without_citing", "claim":
                              f"This reverses the current decision “{r['text']}” ({r['filename']}, {r['date']}) "
                              "without citing it.", "confidence": 0.7, "evidence": [layer.claim_evidence(r)],
                              "implicit": False, "claim_id": r["id"]})
    seen, out = set(), []
    for it in sorted(items, key=lambda i: -i["confidence"]):
        if it["claim_id"] not in seen:
            seen.add(it["claim_id"])
            out.append(it)
    return out


def radar(user: Dict[str, Any], text: str, session_id: str = "default", paused: bool = False) -> Dict[str, Any]:
    """F1 + F2a on a draft. Fires at ≥12 words or after a pause; rate-limited per session."""
    words = len(text.split())
    if words < 12 and not paused:
        return envelope("F1+F2a", "Keep typing — the radar checks drafts of 12 words or more, or after a pause.", [])
    scope = access.scope_of(user)
    with _radar_lock:
        st = _radar_session(user, session_id)
        wait = ALERT_INTERVAL_S - (time.time() - st["last"])
    items = guardrail(scope, text) + deja_vu(scope, user, text)
    with _radar_lock:
        dismissed = set(st["dismissed"])
    items = [i for i in items if i["claim_id"] not in dismissed]
    env = envelope("F1+F2a", "", items)
    alerts = [i for i in env["items"] if i.get("feature") == "F1"]
    if alerts and wait > 0:  # ambient alerts: at most one every 10 s
        env["items"] = [i for i in env["items"] if i.get("feature") != "F1"]
        env["warnings"].append(f"Radar alert held back for {wait:.0f}s (max one alert every 10 seconds).")
        alerts = []
    env["items"] = env["items"][:MAX_VISIBLE]
    if alerts:
        with _radar_lock:
            st["last"] = time.time()
    f1 = sum(1 for i in env["items"] if i.get("feature") == "F1")
    f2 = sum(1 for i in env["items"] if i.get("feature") == "F2a")
    env["summary"] = (f"{f1} past problem(s) look like this; {f2} guardrail warning(s)." if (f1 or f2)
                      else "Nothing in the hub's memory matches this draft.")
    env["signature"] = signature(text)
    return env


# ---- F2b: decision autopsy ----------------------------------------------------------------------

def autopsy(user: Dict[str, Any], question: str) -> Dict[str, Any]:
    scope = access.scope_of(user)
    rows = layer.claims(scope)
    by_id = {r["id"]: r for r in rows}
    hits = retrieval.search(scope, question, top_k=8).hits
    hit_docs = [h.row["document_id"] for h in hits]
    qterms = layer.subject_terms(question)
    decisions = [r for r in rows if r["kind"] == "decision" and r["document_id"] in hit_docs]
    if not decisions:
        return envelope("F2b", "No decision on this topic was found.", [], not_found=[f"decision for: {question}"])

    def rel(r):
        linked = bool(r["superseded_by"]) or any(r["id"] in (x["supersedes"] or []) or
                                                 (x["superseded_by"] == r["id"]) for x in rows)
        return (layer.jaccard(qterms, layer.subject_terms(r["text"] + " " + r["title"])) + (0.5 if linked else 0)
                + 0.1 * (len(hit_docs) - hit_docs.index(r["document_id"])) / max(1, len(hit_docs)))

    target = max(decisions, key=rel)
    newer = by_id.get(target["superseded_by"] or "")
    if not newer:  # the target may be the newer decision; autopsy the one it replaced
        older = next((x for x in rows if x["superseded_by"] == target["id"]), None)
        if older:
            target, newer = older, target
    mem = db.one(db.select(db.memories).where(db.memories.c.id == target["memory_id"])) if target["memory_id"] else {}
    tdoc = _doc(target["document_id"])
    t_date = target["effective_date"] or target["date"]
    items: List[Dict[str, Any]] = []
    ev_t = layer.claim_evidence(target)
    context = (mem or {}).get("why") or ""
    items.append({"step": "original_context", "claim": f"Decision ({t_date}): {target['text']}"
                  + (f" Context: {context}" if context else ""), "confidence": 0.95, "evidence": [ev_t]})
    alts = (mem or {}).get("alternatives") or ""
    items.append({"step": "alternatives_rejected", "claim": alts or NOT_FOUND, "confidence": 0.9 if alts else 0.0,
                  "evidence": [ev_t] if alts else []})
    doc_text = (db.one(db.select(db.documents.c.text).where(db.documents.c.id == target["document_id"])) or {}).get("text", "")
    trade = [s for _, s in layer._sentences(doc_text) if re.search(r"\b(trade-?off|accept\w*|risk|cost|downside|depend\w*)\b", s, re.I)]
    items.append({"step": "tradeoffs_accepted", "claim": " ".join(trade[:2]) or NOT_FOUND,
                  "confidence": 0.75 if trade else 0.0, "evidence": [layer.evidence(tdoc, trade[0])] if trade else []})
    tterms = layer.subject_terms(target["text"] + " " + context)
    later = [r for r in rows if (r["effective_date"] or r["date"] or "") > (t_date or "") and r["id"] != target["id"]
             and (r["startup"] == target["startup"]) and r["kind"] in ("root_cause", "fact", "decision", "resolution")
             and (layer.jaccard(tterms, layer.subject_terms(r["text"])) >= 0.08 or (newer and r["id"] == newer["id"]))]
    later.sort(key=lambda r: r["effective_date"] or r["date"] or "")
    happened = [f"{r['effective_date'] or r['date']}: {r['text']}" for r in later[:4]]
    items.append({"step": "what_happened", "claim": " → ".join(happened) or NOT_FOUND,
                  "confidence": 0.9 if happened else 0.0, "evidence": [layer.claim_evidence(r) for r in later[:4]]})
    if newer:
        verdict, why = "REVERSED", f"Superseded on {newer['effective_date'] or newer['date']} by “{newer['text']}”."
        vev = [ev_t, layer.claim_evidence(newer)]
        nmem = db.one(db.select(db.memories).where(db.memories.c.id == newer["memory_id"])) if newer["memory_id"] else {}
        if (nmem or {}).get("why"):
            why += f" Root failure: {nmem['why']}"
    elif any(r["kind"] == "root_cause" for r in later):
        verdict, why = "PARTIALLY HELD", "Still current, but later documents record problems with it."
        vev = [ev_t] + [layer.claim_evidence(r) for r in later if r["kind"] == "root_cause"][:2]
    elif later:
        verdict, why = "HELD UP", "Still current; later documents report it working."
        vev = [ev_t] + [layer.claim_evidence(r) for r in later[:2]]
    else:
        verdict, why, vev = "TOO EARLY", "No later document reports on it yet.", [ev_t]
    items.append({"step": "verdict", "claim": f"{verdict}. {why}", "verdict": verdict, "confidence": 0.9, "evidence": vev})
    lterms = tterms | (layer.subject_terms(newer["text"] + " " + ((db.one(db.select(db.memories.c.why).where(
        db.memories.c.id == newer["memory_id"])) or {}).get("why") or "")) if newer and newer["memory_id"] else set())
    lessons = [r for r in rows if r["kind"] == "lesson" and r["startup"] == target["startup"]
               and (r["effective_date"] or "") >= (t_date or "") and layer.jaccard(lterms, layer.subject_terms(r["text"])) >= 0.05]
    items.append({"step": "lesson", "claim": lessons[0]["text"] if lessons else NOT_FOUND,
                  "confidence": 0.85 if lessons else 0.0, "evidence": [layer.claim_evidence(lessons[0])] if lessons else []})
    not_found = [i["step"] for i in items if i["claim"] == NOT_FOUND]
    env = envelope("F2b", f"Autopsy of “{target['text'][:120]}” ({target['filename']}, {t_date}): {verdict}.", items,
                   not_found=not_found)
    env["verdict"] = verdict
    return env


# ---- F3: bus factor -----------------------------------------------------------------------------

RISK = ["LOW", "MEDIUM", "HIGH"]


def bus_factor_rows(scope: access.Scope) -> List[Dict[str, Any]]:
    ents = layer.entities_visible(scope)
    owned = layer.edges_visible(scope, "owned_by")
    deps = layer.edges_visible(scope, "depends_on")
    units: Dict[str, Dict[str, Any]] = {}
    for e in owned:
        if e["from_id"] in ents and e["to_id"] in ents:
            units.setdefault(e["from_id"], {"people": {}, "docs": set(), "deps": set()})
            units[e["from_id"]]["people"][e["to_id"]] = e
            units[e["from_id"]]["docs"].add(e["source_doc"])
    for e in deps:
        if e["to_id"] in ents and e["from_id"] in ents:
            units.setdefault(e["to_id"], {"people": {}, "docs": set(), "deps": set()})
            units[e["to_id"]]["deps"].add(e["from_id"])
            units[e["to_id"]]["docs"].add(e["source_doc"])
    out = []
    for uid, u in units.items():
        unit = ents[uid]
        active = [ents[p]["name"] for p in u["people"] if ents[p]["status"] != "departed"]
        departed = [ents[p]["name"] for p in u["people"] if ents[p]["status"] == "departed"]
        dependents = sorted(ents[d]["name"] for d in u["deps"])
        bus = len(active)
        level = 2 if bus <= 1 else (1 if bus == 2 else 0)
        raised = len(dependents) >= 2 and level < 2
        if len(dependents) >= 2:
            level = min(2, level + 1)
        docs = [_doc(d) for d in u["docs"]] + [_doc(ents[p]["status_source_doc"]) for p in u["people"]
                                                if ents[p]["status"] == "departed" and ents[p]["status_source_doc"]]
        ev = []
        for d in docs:
            if d and d["id"] not in {x["document_id"] for x in ev}:
                spans = [e["reasoning"] for e in owned + deps if e["source_doc"] == d["id"] and uid in (e["from_id"], e["to_id"])]
                spans += [ents[p]["status_span"] for p in u["people"] if ents[p]["status_source_doc"] == d["id"]]
                ev.append(layer.evidence(d, " ".join(dict.fromkeys(s for s in spans if s))))
        out.append({"unit": unit["name"], "unit_id": uid, "unit_type": unit["type"], "bus_factor": bus,
                    "active_people": active, "departed_people": departed, "dependent_projects": dependents,
                    "risk": RISK[level], "raised_by_dependencies": raised, "evidence": ev})
    out.sort(key=lambda r: (-RISK.index(r["risk"]), r["bus_factor"], -len(r["dependent_projects"])))
    return out


def bus_factor(user: Dict[str, Any], query: str = "") -> Dict[str, Any]:
    scope = access.scope_of(user)
    rows = bus_factor_rows(scope)
    q = layer.subject_terms(query) - {"single", "point", "failure", "who", "owns", "know", "knows", "risk", "leaves",
                                       "bus", "factor"}
    if q:
        hit = [r for r in rows if q & layer.subject_terms(r["unit"])]
        rows = hit or rows
    items = [{"claim": f"{r['unit']}: bus factor {r['bus_factor']} → {r['risk']} risk. Active: "
                       f"{', '.join(r['active_people']) or 'none'}; departed: {', '.join(r['departed_people']) or 'none'}; "
                       f"used by: {', '.join(r['dependent_projects']) or 'none recorded'}.",
              "confidence": 0.9, "evidence": r["evidence"], "implicit": False, **r} for r in rows]
    top = items[0] if items else None
    summary = (f"Highest risk: {top['unit']} ({top['risk']}, bus factor {top['bus_factor']})." if top
               else "No ownership recorded in the documents you can read.")
    return envelope("F3", summary, items, not_found=[] if items else ["ownership records"])


# ---- F5: time machine ---------------------------------------------------------------------------

PHASE_ORDER = ["problem", "decision", "rollout", "dependency/blocker", "change/reversal", "current state"]


def _phase(r: Dict[str, Any], rows_by_id: Dict[str, Dict[str, Any]]) -> str:
    t = r["text"].lower()
    if r["kind"] == "decision" and r["supersedes"] or (r["kind"] == "decision" and any(
            x.get("superseded_by") == r["id"] for x in rows_by_id.values())) or r["kind"] == "rule" and r["supersedes"]:
        return "change/reversal"
    if r["kind"] == "decision" and re.search(r"\b(paused|stopped|discontinued|abandoned|dropped|cancelled)\b", t):
        return "change/reversal"
    if r["kind"] == "dependency" or re.search(r"\b(delayed|blocked|waiting|needs?|depends?|until|no date)\b", t):
        return "dependency/blocker"
    if r["kind"] in ("root_cause",):
        return "problem"
    if r["kind"] in ("resolution", "fact", "action") or re.search(r"\b(launch|pilot|running|live|onboard|rollout|rolled out)\b", t):
        return "rollout"
    return "decision"


def replay(user: Dict[str, Any], topic: str, date_from: Optional[str] = None, date_to: Optional[str] = None,
           as_of: Optional[str] = None) -> Dict[str, Any]:
    scope = access.scope_of(user)
    if len(topic.strip()) < 3:
        raise HTTPException(400, "Name a project, topic or person.")
    rows = layer.claims(scope)
    named = [s for s in access.startup_names(scope) if s.lower() in topic.lower()]
    hits = retrieval.search(scope, topic, top_k=12).hits
    docs = {h.row["document_id"] for h in hits}
    terms = layer.subject_terms(topic) - {"timeline", "replay", "evolve", "evolved", "history", "how", "did"} - {
        n.lower() for n in named}
    sel = []
    for r in rows:
        if named and r["startup"] not in named:
            continue
        if not named and r["document_id"] not in docs:
            continue
        if not named and terms and not (terms & layer.subject_terms(r["text"] + " " + r["title"])):
            continue
        if r["kind"] == "lesson":
            continue
        d = r["effective_date"] or r["date"]
        if not d or (date_from and d < date_from) or (date_to and d > date_to):
            continue
        sel.append(r)
    by_id = {r["id"]: r for r in rows}
    sel.sort(key=lambda r: (r["effective_date"] or r["date"], r["created_at"]))
    events = []
    for r in sel:
        d = r["effective_date"] or r["date"]
        sup = by_id.get(r["superseded_by"] or "")
        struck = bool(sup) and (not as_of or (sup["effective_date"] or sup["date"]) <= as_of)
        events.append({"date": d, "event": r["text"], "doc": r["filename"], "actor": r["owner"] or NOT_FOUND,
                       "type": _phase(r, by_id), "kind": r["kind"], "struck": struck, "claim_id": r["id"],
                       "superseded_by": sup["text"] if struck else None, "evidence": [layer.claim_evidence(r)]})
    current_state = [e for e in events if not e["struck"] and e["kind"] in ("decision", "rule")]
    snapshot = None
    if as_of:
        sel_ids = {r["id"] for r in sel}
        snap_rows = [r for r in layer.current(rows, as_of) if r["id"] in sel_ids
                     and r["kind"] in ("decision", "rule", "fact", "action", "root_cause", "resolution")]
        snapshot = {"as_of": as_of, "state": [{"date": r["effective_date"] or r["date"], "claim": r["text"],
                                               "doc": r["filename"], "kind": r["kind"]}
                                              for r in sorted(snap_rows, key=lambda r: r["effective_date"] or r["date"])]}
    items = [{"claim": f"{e['date']} · {e['type']}: {e['event']}" + (f" (superseded: {e['superseded_by']})" if e["struck"] else ""),
              "confidence": 0.9, "evidence": e["evidence"], "implicit": False} for e in events]
    summary = (f"{len(events)} events for “{topic}” from {events[0]['date']} to {events[-1]['date']}." if events
               else f"Nothing about “{topic}” in the documents you can read.")
    return envelope("F5", summary, items, not_found=[] if events else [topic],
                    data={"events": events, "phases": PHASE_ORDER, "snapshot": snapshot,
                          "current_state": current_state[-3:]})


# ---- routing (section 3) -------------------------------------------------------------------------

WHY_Q = re.compile(r"\b(why|what changed|history of|reason|rationale|leave|left|abandon\w*|revers\w*|switch\w*)\b", re.I)
WHO_Q = re.compile(r"\b(who (?:knows|owns|maintains|runs)|single point of failure|bus factor|if \w+(?: \w+)? leaves|"
                   r"knowledge silo)\b", re.I)
REPLAY_Q = re.compile(r"\b(replay|timeline|how did .{1,60} evolve|evolution of|time machine)\b", re.I)


def classify(question: str) -> str:
    if REPLAY_Q.search(question):
        return "F5"
    if WHO_Q.search(question):
        return "F3"
    if WHY_Q.search(question):
        return "F2b"
    return "existing"


def side_outputs(user: Dict[str, Any], question: str) -> Dict[str, Any]:
    """New-feature sections to attach beside an unchanged Ask Echo answer."""
    mode = classify(question)
    try:
        if mode == "F2b":
            return {"autopsy": autopsy(user, question)}
        if mode == "F3":
            return {"bus_factor": bus_factor(user, question)}
        if mode == "F5":
            return {"replay": replay(user, re.sub(REPLAY_Q, "", question).strip(" ?:of") or question)}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — a side output never breaks the existing answer
        return {"error": f"{mode}: {exc}"[:300]}
    return {}


def assist(user: Dict[str, Any], event: str, text: str = "", doc_id: Optional[str] = None,
           session_id: str = "default", paused: bool = False, as_of: Optional[str] = None) -> Dict[str, Any]:
    """Section 3 router. Existing outputs are passed through unchanged."""
    if event == "upload":
        if not doc_id:
            raise HTTPException(400, "doc_id is required for an upload event.")
        return document_report(user, doc_id)
    if event == "draft":
        return radar(user, text, session_id, paused)
    if event != "question":
        raise HTTPException(400, "event must be upload, draft or question.")
    from . import ask as ask_mod

    existing = ask_mod.ask(user, text, as_of=as_of, save=False)  # E2, unchanged
    mode = classify(text)
    if mode == "F2b":
        env = autopsy(user, text)
    elif mode == "F3":
        env = bus_factor(user, text)
    elif mode == "F5":
        topic = re.sub(REPLAY_Q, "", text).strip(" ?:of") or text
        env = replay(user, topic, as_of=as_of)
    else:
        return envelope("existing", "Answered by Ask Echo.", [], existing=existing)
    env["existing_feature_output"] = existing
    return env
