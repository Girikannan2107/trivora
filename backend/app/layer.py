"""Shared knowledge layer and F4 — the automatic decision and action extractor.

Every new feature (F1–F5) reads from the same four tables — ``entities``, ``entity_mentions``,
``claims`` and ``layer_edges`` — and no feature keeps a private copy. Decisions, root causes,
resolutions and lessons are *mirrors* of the memory units the existing pipeline already extracted
(``claims.memory_id``): their superseded / active status is always read live from ``memories``, so the
existing conflict engine (E3) stays the single source of truth for them. F4 adds what the existing
pipeline does not record: actions (owner, due date, status), rules with values, risks, dependencies,
ownership, departures, policy ids, explicit and implicit supersession of rules, and missed actions.

Order on upload (the existing steps run first, unchanged): parse → … → link (E3) → cemetery →
discover → **F4**: mirror units → extract claims → resolve entities → rule supersession →
missed-action check → report (with E3's proposals for this document and F3 for the units touched).

Visibility: every read filters ``document_id`` in SQL with the caller's visible-document sub-select.
A supersession, a departure or a missed status is shown only when the document that establishes it
is visible too. Nothing is invented: an owner is stored only when named in the text, a due date only
when stated (relative dates are resolved against the document's date, never today's).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from . import access, db
from .retrieval import content_terms

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DATE_RX = r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(20\d\d)"
POLICY_ID = r"\b([A-Z]{2,5}-\d{1,4})\b"
NAME = r"(?:Dr\. )?[A-Z][a-z]+(?: [A-Z][a-z]+| [A-Z]\.?){1,2}"
SPEAKER = re.compile(r"^((?:Dr\. )?[A-Z][a-z]+(?: [A-Z][a-z]*\.?){0,2}):\s+(.*)$")
# "Label: text" lines that are not a person speaking: e-mail headers and the field labels used in notes
NOT_SPEAKER = {"decision", "decisions", "action", "actions", "note", "notes", "why", "who", "status", "lesson", "lessons",
               "risk", "risks", "attendees", "participants", "present", "absent", "from", "to", "cc", "bcc", "subject",
               "date", "sent", "founder", "founders", "mentor", "mentors", "owner", "owners", "team", "firmware",
               "contact", "agenda", "summary", "outcome", "outcomes", "result", "results", "problem", "fix",
               "root cause", "cause", "goal", "goals", "pilot", "update", "context", "background", "next",
               "next steps", "follow up", "deadline", "due", "budget", "cost", "location", "venue", "time", "where",
               "when", "what", "question", "answer", "q", "a", "reason", "alternatives", "impact", "scope", "plan"}
MONEY = re.compile(r"(?:\bINR|\bRs\.?|₹)\s?(\d[\d,]*(?:\.\d+)?)\s*(lakh|crore)?", re.I)
MEASURE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(%|percent|days?|hours?|minutes?|weeks?|stores|students|readings)\b", re.I)
RULE_CUES = re.compile(r"\b(may|must|can|cannot|can't|only|needs?|limit|up to|at most|maximum|minimum|no more than|"
                       r"required|requires?|approve)\b", re.I)
RISK_CUES = re.compile(r"\b((?i:risk)|single point|only (?:[A-Z][a-z]+ ){1,2}(?:now )?knows?)\b")
DEPART = re.compile(r"(" + NAME + r")(?:,[^.]{0,120}?,)?\s+(?:has\s+)?(?:left|resigned from|departed|quit)\s+"
                    r"(?:the\s+)?(hub|company|team|startup|programme|incubator|organisation|organization)")
OWNS = re.compile(r"(" + NAME + r")\s+(?:maintains|owns|runs|manages|is responsible for)\s+(?:the\s+)?([^.,;]{3,80})")
CO_MAINT = re.compile(r"(" + NAME + r"),\s+who\s+(?:co-)?(?:maintained|owned|ran|managed)\s+(?:the\s+)?([^.,;]{3,80})")
RELIES = re.compile(r"((?:[A-Z][A-Za-z]+)(?:,\s*[A-Z][A-Za-z]+)*(?:,?\s+and\s+[A-Z][A-Za-z]+)?)\s+"
                    r"(?:rel(?:y|ies) on|depends? on|need)\s+(?:the\s+)?([^.,;]{3,60}?)(?:\s+for\b|[.,;]|$)")
NEG_CUES = re.compile(r"\b(never (?:received|got|sent)|did not (?:receive|get)|didn't (?:receive|get)|were not (?:told|"
                      r"informed|enrolled|notified)|was not (?:sent|done)|not (?:sent|notified)|was missed|missed|"
                      r"locked out|nobody (?:told|sent|enrolled)|no one (?:told|sent))\b", re.I)
GENERIC = {"decision", "action", "will", "rule", "policy", "from", "only", "may", "must", "can", "without", "need",
           "needs", "the", "inr", "up", "to", "sign", "off", "effect", "effective", "takes", "date"} | set(MONTHS)

MIRROR_KIND = {"decision": "decision", "stop": "decision", "change": "rule", "issue": "root_cause",
               "solution": "resolution", "lesson": "lesson", "fact": "fact"}


# ---- small parsers -------------------------------------------------------------------------

def _date(text: str) -> Optional[str]:
    m = re.search(DATE_RX, text, re.I)
    if not m:
        return None
    try:
        return date(int(m.group(3)), MONTHS.index(m.group(2).lower()) + 1, int(m.group(1))).isoformat()
    except ValueError:
        return None


def resolve_due(text: str, doc_date: Optional[str]) -> Optional[str]:
    """A stated due date; relative ones ("by Friday", "within two weeks") use the document's date."""
    m = re.search(r"\b(?:by|before|no later than|until)\s+" + DATE_RX, text, re.I)
    if m:
        return _date(m.group(0))
    if not doc_date:
        return None
    base = datetime.fromisoformat(doc_date[:10]).date()
    m = re.search(r"\b(?:by|before)\s+(this\s+|next\s+)?(" + "|".join(WEEKDAYS) + r")\b", text, re.I)
    if m:
        target = WEEKDAYS.index(m.group(2).lower())
        days = (target - base.weekday()) % 7 or 7
        if (m.group(1) or "").strip().lower() == "next":
            days += 7
        return (base + timedelta(days=days)).isoformat()
    m = re.search(r"\bwithin\s+(\d+|one|two|three|four)\s+(day|week)s?\b", text, re.I)
    if m:
        n = {"one": 1, "two": 2, "three": 3, "four": 4}.get(m.group(1).lower(), None) or int(m.group(1))
        return (base + timedelta(days=n * (7 if m.group(2).lower() == "week" else 1))).isoformat()
    m = re.search(r"\bby (?:the )?end of (?:the |this )?(week|month)\b", text, re.I)
    if m:
        if m.group(1).lower() == "week":
            return (base + timedelta(days=(6 - base.weekday()))).isoformat()
        nxt = (base.replace(day=28) + timedelta(days=4)).replace(day=1)
        return (nxt - timedelta(days=1)).isoformat()
    return None


def effective_date(text: str) -> Optional[str]:
    m = re.search(r"\b(?:from|effective(?: from)?|with effect from|takes effect on|starting|as of|goes live on)\s+"
                  + DATE_RX, text, re.I)
    return _date(m.group(0)) if m else None


def value_of(text: str) -> Tuple[Optional[float], str]:
    m = MONEY.search(text)
    if m:
        v = float(m.group(1).replace(",", ""))
        mult = {"lakh": 100_000, "crore": 10_000_000}.get((m.group(2) or "").lower(), 1)
        return v * mult, "INR"
    m = MEASURE.search(text)
    if m:
        unit = m.group(2).lower().rstrip("s")
        return float(m.group(1)), {"percent": "%"}.get(unit, unit)
    return None, ""


def subject_terms(text: str) -> Set[str]:
    t = re.sub(DATE_RX, " ", text, flags=re.I)
    t = MONEY.sub(" ", t)
    return {w for w in content_terms(t) if not w.isdigit() and w not in GENERIC and len(w) > 2}


def jaccard(a: Set[str], b: Set[str]) -> float:
    return len(a & b) / max(1, len(a | b))


def _sentences(chunk_text: str) -> List[Tuple[str, str]]:
    """(speaker or "", sentence) pairs; transcript lines keep their speaker."""
    out: List[Tuple[str, str]] = []
    for line in chunk_text.splitlines():
        line = line.strip().lstrip("-*• ").strip()
        if not line or line.startswith(">") or line.startswith("#") or line.startswith("|"):
            continue  # quotes, headings and table rows (cells, not sentences; the extractor skips them too)
        speaker, body = "", line
        m = SPEAKER.match(line)
        if m and m.group(1).lower() not in NOT_SPEAKER:
            speaker, body = m.group(1), m.group(2)
        body = re.sub(r"\b(Dr|Mr|Ms|Mrs|Prof)\.\s", r"\1§ ", body)
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", body):
            s = s.strip().replace("§", ".")
            if len(s) > 8:
                out.append((speaker, s))
    return out


def policy_ids(text: str) -> List[str]:
    return list(dict.fromkeys(re.findall(POLICY_ID, text)))


# ---- entities --------------------------------------------------------------------------------

def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().strip(".,;:")).strip()


def _unit_name(phrase: str) -> str:
    p = _norm(re.sub(r"^(?:the|our|a|an)\s+", "", phrase.strip(), flags=re.I))
    p = re.split(r"\s+(?:for|that|which|who|so|because|to|and)\b", p)[0]
    # time phrases are not part of the name ("maintains the depot charging schedule from now on")
    p = re.sub(r"\s+(?:from now on|from today|going forward|for now|now|from|since|starting|until|as of|after|"
               r"before)\b.*$", "", p, flags=re.I)
    return p[:80]


def entity(etype: str, name: str, confidence: float = 0.9) -> str:
    """Find or create an entity. People merge by name and unambiguous first-name alias."""
    name = _norm(name)
    low = name.lower()
    rows = db.rows(db.select(db.entities).where(db.entities.c.type == etype))
    for r in rows:
        if r["name"].lower() == low or low in [a.lower() for a in (r["aliases"] or [])]:
            return r["id"]
    if etype == "person":
        first = low.split()[0]
        if " " not in low:  # "Karthik" → "Karthik Raja" only when exactly one person matches
            cands = [r for r in rows if r["name"].lower().split()[0] == first]
            if len(cands) == 1:
                c = cands[0]
                db.execute(db.update(db.entities).where(db.entities.c.id == c["id"]).values(
                    aliases=list(dict.fromkeys((c["aliases"] or []) + [name]))))
                return c["id"]
            confidence = min(confidence, 0.6)
        else:  # a full name may complete an earlier first-name-only entity
            cands = [r for r in rows if " " not in r["name"] and r["name"].lower() == first]
            if len(cands) == 1:
                c = cands[0]
                db.execute(db.update(db.entities).where(db.entities.c.id == c["id"]).values(
                    name=name, aliases=list(dict.fromkeys((c["aliases"] or []) + [c["name"]])), confidence=0.9))
                return c["id"]
    eid = db.new_id()
    db.insert_row(db.entities, {"id": eid, "type": etype, "name": name, "aliases": [], "status": "unknown",
                                "status_source_doc": None, "status_span": "", "confidence": confidence,
                                "created_at": db.iso()})
    return eid


def _mention(eid: str, doc_id: str, role: str, span: str = "") -> None:
    db.insert_row(db.entity_mentions, {"id": db.new_id(), "entity_id": eid, "document_id": doc_id, "role": role,
                                       "span": span[:500]})


def _edge(a: str, b: str, rel: str, doc_id: str, reasoning: str = "", conf: float = 0.85) -> None:
    db.insert_row(db.layer_edges, {"id": db.new_id(), "from_id": a, "to_id": b, "relation": rel, "source_doc": doc_id,
                                   "reasoning": reasoning[:500], "confidence": conf, "created_at": db.iso()})


def _people_in(text: str, known: Iterable[str]) -> List[str]:
    found = []
    for n in known:
        if n and re.search(r"\b" + re.escape(n) + r"\b", text):
            found.append(n)
    return found


# ---- F4: extraction --------------------------------------------------------------------------

def clear_document(doc_id: str) -> None:
    """Remove this document's layer rows and undo statuses it established (reprocess / delete)."""
    ids = [r["id"] for r in db.rows(db.select(db.claims.c.id).where(db.claims.c.document_id == doc_id))]
    if ids:
        db.execute(db.update(db.claims).where(db.claims.c.superseded_by.in_(ids)).values(
            superseded_by=None, supersede_doc=None, implicit=False))
        db.execute(db.delete(db.layer_edges).where(db.or_(db.layer_edges.c.from_id.in_(ids),
                                                          db.layer_edges.c.to_id.in_(ids))))
    db.execute(db.update(db.claims).where(db.claims.c.status_doc == doc_id).values(
        status="open", status_doc=None, status_reason=""))
    db.execute(db.update(db.entities).where(db.entities.c.status_source_doc == doc_id).values(
        status="unknown", status_source_doc=None, status_span=""))
    db.execute(db.delete(db.layer_edges).where(db.layer_edges.c.source_doc == doc_id))
    db.execute(db.delete(db.entity_mentions).where(db.entity_mentions.c.document_id == doc_id))
    db.execute(db.delete(db.claims).where(db.claims.c.document_id == doc_id))


def _claim(doc: Dict, chunk_id: Optional[str], kind: str, text: str, **kw: Any) -> Dict[str, Any]:
    row = {"id": db.new_id(), "document_id": doc["id"], "chunk_id": chunk_id, "memory_id": None, "kind": kind,
           "text": text.strip()[:2000], "subject": " ".join(sorted(subject_terms(text)))[:300], "value": None,
           "unit": "", "owner": None, "due_date": None, "effective_date": doc["doc_date"], "status": "unknown",
           "status_doc": None, "status_reason": "", "supersedes": [], "superseded_by": None, "supersede_doc": None,
           "scope": "", "implicit": False, "confidence": 0.8, "evidence_span": text.strip()[:500],
           "startup": doc["startup"], "refs": policy_ids(text), "created_at": db.iso()}
    row.update(kw)
    return row


def extract_document(doc_id: str) -> Dict[str, Any]:
    """F4 for one document. Idempotent: clears this document's layer rows first."""
    doc = db.one(db.select(db.documents).where(db.documents.c.id == doc_id))
    if not doc:
        return {}
    clear_document(doc_id)
    chunks = db.rows(db.select(db.chunks).where(db.chunks.c.document_id == doc_id).order_by(db.chunks.c.ord))
    mems = db.rows(db.select(db.memories).where(db.memories.c.document_id == doc_id))
    users = [u["full_name"] for u in db.rows(db.select(db.users.c.full_name))]
    startups = [s["name"] for s in db.rows(db.select(db.startups.c.name))]
    full_text = "\n".join(c["text"] for c in chunks)

    # 1. metadata: author, participants, speakers
    speakers: List[str] = []
    for c in chunks:
        for line in c["text"].splitlines():
            m = SPEAKER.match(line.strip())
            if m and m.group(1).lower() not in NOT_SPEAKER:
                speakers.append(m.group(1))
    participants: List[str] = []
    m = re.search(r"^(?:Attendees|Participants|Present):\s*(.+)$", full_text, re.M | re.I)
    if m:
        participants = [_norm(p) for p in re.split(r",|;| and ", m.group(1)) if _norm(p)]
    known_people = list(dict.fromkeys(participants + speakers + users))
    touched: Dict[str, str] = {}  # entity id -> name
    if doc["author"] and doc["author"] != "unknown":
        eid = entity("person", doc["author"])
        _mention(eid, doc_id, "author")
        touched[eid] = doc["author"]
    for p in dict.fromkeys(participants + speakers):
        eid = entity("person", p)
        _mention(eid, doc_id, "participant")
        touched[eid] = p
    if doc["startup"]:
        eid = entity("team", doc["startup"])
        _mention(eid, doc_id, "mentioned")
    own_policy = policy_ids(doc["title"])
    for pid in own_policy:
        _mention(entity("policy", pid), doc_id, "mentioned", doc["title"])

    # 2. mirror the existing memory units (read-only use of the existing pipeline's output)
    rows: List[Dict[str, Any]] = []
    mirrored_text: Dict[str, Dict[str, Any]] = {}
    for mu in mems:
        kind = MIRROR_KIND.get(mu["kind"])
        if not kind:
            continue
        text = mu["statement"] if kind != "root_cause" or not mu["why"] else f"{mu['statement']} Cause: {mu['why']}"
        val, unit = value_of(mu["statement"])
        r = _claim(doc, mu["chunk_id"], kind, text, memory_id=mu["id"], effective_date=effective_date(mu["statement"])
                   or (mu["valid_from"] or doc["doc_date"] or "")[:10] or None, confidence=float(mu["confidence"] or 0.7),
                   value=val, unit=unit, owner=_owner_from_who(mu["who"], known_people),
                   status="open" if kind == "decision" else "unknown")
        rows.append(r)
        mirrored_text[mu["statement"].strip().rstrip(".").lower()] = r

    # 3. sentence pass: actions, rules, risks, ownership, dependencies, departures, policy references
    section_of = {c["id"]: (c["section"] or "").lower() for c in chunks}
    for c in chunks:
        prev: Optional[Dict[str, Any]] = None
        for speaker, s in _sentences(c["text"]):
            low = s.lower()
            key = re.sub(r"^(decision|action|lesson|note):\s*", "", s, flags=re.I).strip().rstrip(".").lower()
            mirror = next((v for k, v in mirrored_text.items() if k and (k == key or k in key)), None)
            # a follow-up sentence ("It takes effect on … and supersedes LAB-3.") belongs to the previous claim
            if prev is not None and re.match(r"^(it|this)\b", low) and re.search(r"effect|supersed|replac|applies", low):
                eff = effective_date(s) or _date(s)
                if eff:
                    prev["effective_date"] = eff
                prev["refs"] = list(dict.fromkeys((prev["refs"] or []) + policy_ids(s)))
                prev["evidence_span"] = (prev["evidence_span"] + " " + s)[:500]
                continue
            if re.match(r"^action:", low) or (re.search(r"\b(will|to)\b", low) and resolve_due(s, None)
                                              and _people_in(s, known_people)):
                body = re.sub(r"^action:\s*", "", s, flags=re.I)
                owner = None
                if re.match(r"^(i|we) will\b", body, re.I) and speaker:
                    owner = speaker
                else:
                    mo = re.match(r"^(" + NAME + r")\s+(?:to|will|shall)\b", body)
                    if mo:
                        owner = mo.group(1)
                due = resolve_due(body, doc["doc_date"])
                status = "done" if re.search(r"\b(done|completed|finished|sent)\b", low) else "open"
                task = re.sub(r"^(?:(?:I|We) will|" + NAME + r" (?:to|will|shall))\s+", "", body).strip()
                rows.append(_claim(doc, c["id"], "action", task, owner=owner, due_date=due, status=status,
                                   confidence=0.9 if owner and due else 0.75, evidence_span=s))
                if owner:
                    eid = entity("person", owner)
                    _mention(eid, doc_id, "owner", s)
                    touched[eid] = owner
                prev = rows[-1]
                continue
            val, unit = value_of(s)
            if mirror is not None:
                if val is not None and mirror["value"] is None:
                    mirror["value"], mirror["unit"] = val, unit
                eff = effective_date(s)
                if eff:
                    mirror["effective_date"] = eff
                mirror["refs"] = list(dict.fromkeys((mirror["refs"] or []) + policy_ids(s)))
                prev = mirror
            elif val is not None and RULE_CUES.search(s) and unit == "INR" or (
                    val is not None and section_of[c["id"]].startswith(("rule", "policy"))):
                rows.append(_claim(doc, c["id"], "rule", s, value=val, unit=unit,
                                   effective_date=effective_date(s) or doc["doc_date"], confidence=0.85,
                                   scope=_scope_of(s)))
                prev = rows[-1]
            elif RISK_CUES.search(s) or section_of[c["id"]].startswith("risk"):
                rows.append(_claim(doc, c["id"], "risk", re.sub(r"^risk:\s*", "", s, flags=re.I), confidence=0.8,
                                   evidence_span=s))
                prev = rows[-1]
            # ownership / maintenance
            for mo in list(OWNS.finditer(s)) + list(CO_MAINT.finditer(s)):
                person, unit_phrase = mo.group(1), mo.group(2)
                if person in startups:
                    continue
                unit_name = _unit_name(unit_phrase)
                if unit_name.lower() in ("this policy", "policy", "it"):
                    unit_name = own_policy[0] if own_policy else doc["title"]
                    utype = "policy"
                else:
                    utype = "policy" if re.fullmatch(POLICY_ID, unit_name) else "system"
                pid, uid = entity("person", person), entity(utype, unit_name)
                _mention(pid, doc_id, "maintainer", s)
                _mention(uid, doc_id, "mentioned", s)
                _edge(uid, pid, "owned_by", doc_id, s)
                touched[pid], touched[uid] = person, unit_name
            # dependencies: "LearnLoop, PayKirana and AgroSense rely on the investor CRM"
            for mo in RELIES.finditer(s):
                teams = [t for t in re.split(r",\s*|\s+and\s+", mo.group(1)) if t in startups]
                if not teams:
                    continue
                unit_name = _unit_name(mo.group(2))
                uid = entity("system", unit_name)
                _mention(uid, doc_id, "mentioned", s)
                touched[uid] = unit_name
                for t in teams:
                    tid = entity("team", t)
                    _mention(tid, doc_id, "mentioned", s)
                    _edge(tid, uid, "depends_on", doc_id, s)
                rows.append(_claim(doc, c["id"], "dependency", s, subject=unit_name, confidence=0.85))
            # departures — only from explicit text
            for mo in DEPART.finditer(s):
                pid = entity("person", mo.group(1))
                db.execute(db.update(db.entities).where(db.entities.c.id == pid).values(
                    status="departed", status_source_doc=doc_id, status_span=s[:500]))
                _mention(pid, doc_id, "mentioned", s)
                touched[pid] = mo.group(1)
            # other named people
            for p in _people_in(s, known_people):
                pid = entity("person", p)
                if pid not in touched:
                    _mention(pid, doc_id, "mentioned", s)
                    touched[pid] = p
    for r in rows:
        r["refs"] = [x for x in (r["refs"] or []) if x not in own_policy]
        for pid in r["refs"]:
            _mention(entity("policy", pid), doc_id, "mentioned", r["evidence_span"])
    db.insert_many(db.claims, rows) if rows else None

    # 4. rule supersession (explicit by policy id, or implicit by same subject + different value)
    supersessions = _link_rules(doc, rows)
    # 5. missed actions — both directions
    missed = _missed_actions(doc, rows)
    return {"claims": rows, "supersessions": supersessions, "missed": missed, "touched": touched}


def _owner_from_who(who: str, known: List[str]) -> Optional[str]:
    if not who or who == "unknown":
        return None
    named = _people_in(who, known)
    return min(named, key=lambda n: who.find(n)) if named else None  # the first person named


def _scope_of(sentence: str) -> str:
    m = re.search(r"\bonly (?:for|to|in|on) ([^.,;]{3,80})", sentence, re.I)
    return m.group(1).strip() if m else ""


def _policy_doc(pid: str) -> List[str]:
    return [d["id"] for d in db.rows(db.select(db.documents.c.id, db.documents.c.title))
            if pid in policy_ids(d["title"])]


def _link_rules(doc: Dict[str, Any], new_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    eff = lambda r: r["effective_date"] or ""  # noqa: E731
    for new in new_rows:
        if new["kind"] not in ("rule", "decision") or new["value"] is None:
            continue
        cited_docs = {d for pid in (new["refs"] or []) for d in _policy_doc(pid)}
        olds = db.rows(db.select(db.claims).where(db.and_(
            db.claims.c.document_id != doc["id"], db.claims.c.kind.in_(["rule", "decision"]),
            db.claims.c.value.isnot(None), db.claims.c.unit == new["unit"])))
        for old in olds:
            if eff(old) > eff(new) or old["superseded_by"]:
                continue
            sim = jaccard(set(old["subject"].split()), set(new["subject"].split()))
            explicit = old["document_id"] in cited_docs
            if not explicit and (sim < 0.5 or old["value"] == new["value"]):
                continue
            conf = 0.95 if explicit else (0.88 if sim >= 0.6 else 0.75)
            reason = (f"Cites {', '.join(new['refs'])} explicitly." if explicit else
                      f"Same subject (overlap {sim:.2f}), new value {new['value']:,.0f} {new['unit']} vs "
                      f"{old['value']:,.0f}; the newer document does not cite the older policy — implicit supersession.")
            db.execute(db.update(db.claims).where(db.claims.c.id == old["id"]).values(
                superseded_by=new["id"], supersede_doc=doc["id"], implicit=not explicit))
            db.execute(db.update(db.claims).where(db.claims.c.id == new["id"]).values(
                supersedes=list(dict.fromkeys((new["supersedes"] or []) + [old["id"]])), confidence=conf,
                implicit=not explicit, scope=new["scope"] or _scope_of(new["text"])))
            _edge(new["id"], old["id"], "supersedes", doc["id"], reason, conf)
            out.append({"new": new["id"], "old": old["id"], "implicit": not explicit, "confidence": conf,
                        "reason": reason})
    # explicit supersession of a policy id with no matching value (e.g. "supersedes lab rule LAB-3")
    for new in new_rows:
        for pid in new["refs"] or []:
            if not _policy_doc(pid):
                out.append({"new": new["id"], "old": None, "implicit": False, "confidence": 0.9,
                            "reason": f"Supersedes {pid} (the policy document itself is not in the knowledge base)."})
    return out


def _action_terms(task: str) -> Set[str]:
    return {t for t in subject_terms(task) if t not in {"email", "every", "founder", "steps", "send"}} | (
        {"email"} if "email" in task.lower() else set())


def _missed_actions(doc: Dict[str, Any], new_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    if not doc["doc_date"]:
        return out
    text = doc["text"] or ""
    sentences = [s for _, s in _sentences(text)]

    def consequence(action: Dict[str, Any], later_doc: Dict[str, Any], later_sents: List[str]) -> Optional[str]:
        terms = _action_terms(action["text"])
        for s in later_sents:
            if NEG_CUES.search(s) and len(terms & subject_terms(s)) >= 2:
                return s
        return None

    # (a) this document shows the consequence of an earlier action whose due date has passed
    opens = db.rows(db.select(db.claims).where(db.and_(db.claims.c.kind == "action", db.claims.c.status == "open",
                                                      db.claims.c.due_date.isnot(None),
                                                      db.claims.c.document_id != doc["id"])))
    for a in opens:
        if a["due_date"] < doc["doc_date"][:10]:
            span = consequence(a, doc, sentences)
            if span:
                _mark_missed(a, doc, span)
                out.append({"action": a["id"], "evidence_doc": doc["id"], "span": span})
    # (b) an action in this document already has a later consequence document
    for a in new_rows:
        if a["kind"] != "action" or not a["due_date"] or a["status"] != "open":
            continue
        for d in db.rows(db.select(db.documents).where(db.and_(db.documents.c.doc_date > a["due_date"],
                                                               db.documents.c.id != doc["id"]))):
            span = consequence(a, d, [s for _, s in _sentences(d["text"] or "")])
            if span:
                _mark_missed(a, d, span)
                out.append({"action": a["id"], "evidence_doc": d["id"], "span": span})
                break
    return out


def _mark_missed(action: Dict[str, Any], later_doc: Dict[str, Any], span: str) -> None:
    db.execute(db.update(db.claims).where(db.claims.c.id == action["id"]).values(
        status="missed", status_doc=later_doc["id"], confidence=0.8,
        status_reason=f"Due {action['due_date']}; {later_doc['title']} ({later_doc['doc_date']}) shows the consequence: {span}"[:1000]))
    _edge(later_doc["id"], action["id"], "caused_by", later_doc["id"], span, 0.8)


# ---- reads (all scoped in SQL) -----------------------------------------------------------------

def _docs(scope: access.Scope) -> Dict[str, Dict[str, Any]]:
    return {d["id"]: d for d in access.documents(scope, ready_only=True, columns=[
        db.documents.c.id, db.documents.c.title, db.documents.c.filename, db.documents.c.doc_date,
        db.documents.c.startup, db.documents.c.visibility, db.documents.c.doc_date.label("date")])}


def claims(scope: access.Scope, where: Iterable[Any] = ()) -> List[Dict[str, Any]]:
    """Visible claims with live status: superseded / missed only when the establishing doc is visible."""
    stmt = db.select(db.claims).where(db.claims.c.document_id.in_(access.visible_doc_ids(scope)))
    for w in where:
        stmt = stmt.where(w)
    rows = db.rows(stmt)
    docs = _docs(scope)
    mem_ids = [r["memory_id"] for r in rows if r["memory_id"]]
    mem_status = {m["id"]: m for m in db.rows(db.select(db.memories.c.id, db.memories.c.status,
                                                         db.memories.c.invalid_at).where(db.memories.c.id.in_(mem_ids)))}
    sup_by_mem: Dict[str, Tuple[str, str]] = {}
    for e in access.edges(scope, where=[db.edges.c.relation == "supersedes"]):
        sup_by_mem[e["target_id"]] = (e["source_id"], e["created_at"])
    mem_to_claim = {r["memory_id"]: r["id"] for r in rows if r["memory_id"]}
    for r in rows:
        d = docs.get(r["document_id"]) or {}
        r["filename"], r["title"], r["date"] = d.get("filename", ""), d.get("title", ""), (d.get("doc_date") or "")[:10]
        if r["superseded_by"] and r["supersede_doc"] not in docs:
            r["superseded_by"], r["implicit"] = None, False
        if r["status"] == "missed" and r["status_doc"] not in docs:
            r["status"], r["status_reason"] = "open", ""
        if r["memory_id"] and r["memory_id"] in mem_status:  # E3 is the source of truth for mirrored units
            ms = mem_status[r["memory_id"]]["status"]
            if ms == "superseded" and r["memory_id"] in sup_by_mem:
                r["superseded_by"] = mem_to_claim.get(sup_by_mem[r["memory_id"]][0])
            r["memory_status"] = ms
    return rows


def current(rows: List[Dict[str, Any]], as_of: Optional[str] = None) -> List[Dict[str, Any]]:
    """Latest non-superseded claims by effective date (optionally as of a date)."""
    by_id = {r["id"]: r for r in rows}
    out = []
    for r in rows:
        if as_of and (r["effective_date"] or r["date"] or "9999") > as_of:
            continue
        sup = by_id.get(r["superseded_by"]) if r["superseded_by"] else None
        if sup and (not as_of or (sup["effective_date"] or sup["date"] or "9999") <= as_of):
            continue
        out.append(r)
    return sorted(out, key=lambda r: r["effective_date"] or r["date"] or "", reverse=True)


def entities_visible(scope: access.Scope) -> Dict[str, Dict[str, Any]]:
    vis = access.visible_doc_ids(scope)
    ments = db.rows(db.select(db.entity_mentions).where(db.entity_mentions.c.document_id.in_(vis)))
    ids = {m["entity_id"] for m in ments}
    docs = _docs(scope)
    out = {}
    for e in db.rows(db.select(db.entities).where(db.entities.c.id.in_(list(ids)))):
        if e["status"] == "departed" and e["status_source_doc"] not in docs:
            e["status"], e["status_source_doc"], e["status_span"] = "unknown", None, ""
        e["mentions"] = [m for m in ments if m["entity_id"] == e["id"]]
        out[e["id"]] = e
    return out


def edges_visible(scope: access.Scope, relation: Optional[str] = None) -> List[Dict[str, Any]]:
    stmt = db.select(db.layer_edges).where(db.layer_edges.c.source_doc.in_(access.visible_doc_ids(scope)))
    if relation:
        stmt = stmt.where(db.layer_edges.c.relation == relation)
    return db.rows(stmt)


def evidence(doc: Dict[str, Any], span: str) -> Dict[str, str]:
    return {"filename": doc.get("filename") or doc.get("title", ""), "date": (doc.get("doc_date") or doc.get("date") or "")[:10],
            "span": (span or "")[:400], "document_id": doc.get("id", "")}


def claim_evidence(c: Dict[str, Any]) -> Dict[str, str]:
    return {"filename": c["filename"], "date": c["date"], "span": c["evidence_span"][:400],
            "document_id": c["document_id"], "claim_id": c["id"]}
