"""Knowledge-unit extraction: from chunks to decisions, issues, solutions, lessons, stops, changes and facts.

Two paths, one schema (:class:`Unit`, validated by Pydantic):

* **LLM** (Gemma, when configured): the chunk is sent as delimited data with the schema; the reply
  is parsed and validated, and any unit whose statement is not supported by the chunk text is dropped.
* **Heuristic** (always available): section headings ("Decision", "Root cause", "Fix", "Lessons",
  "Why we stopped" …) and sentence cues ("Decision:", "we will", "discontinued", "because" …).

Rules either way: a unit keeps the chunk it came from; ``why`` / ``who`` / dates are only filled
when the text states them (otherwise empty / ``unknown``); nothing is invented.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field, ValidationError

from . import llm
from .concepts import concept_tokens, kinds

Kind = Literal["decision", "issue", "solution", "lesson", "stop", "change", "fact", "idea"]
KINDS = ["decision", "issue", "solution", "lesson", "stop", "change", "fact", "idea"]


class Unit(BaseModel):
    kind: Kind
    statement: str = Field(min_length=12, max_length=600)
    why: str = ""
    who: str = "unknown"
    alternatives: str = ""
    date: Optional[str] = None  # ISO date when the text states one
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)


SECTION_KIND = [
    (r"^decision|decision record", "decision"),
    (r"^(problem|issue|what we see|symptoms?)\b", "issue"),
    (r"^(fix|solution|what we did|resolution)\b", "solution"),
    (r"^lessons?\b", "lesson"),
    (r"^(change|policy change|what changed)\b", "change"),
    (r"^(outcome|results?|plan|pilot|goals?)\b", "fact"),
    (r"^(proposal|idea)\b", "idea"),
]
SECTION_ATTACH = {"why": "why", "root cause": "why", "why we stopped": "why", "alternatives considered": "alternatives",
                  "who": "who", "status": "status", "why now": "why"}

STOP_CUES = r"\b(discontinued|abandoned|shut down|wound down|paused|pausing|stopped|cancelled|halted|dropped the)\b"
DECISION_CUES = r"^(decision:)|\b(we decided|we will|we are switching|we're switching|we chose|decided to|this replaces)\b"
ISSUE_CUES = r"\b(went missing|go missing|gaps?|silent|fail(s|ed|ing)?|problem|issue|delayed|drops?|disappear)\b"
CHANGE_CUES = r"\b(reopened|now available|no longer|was changed|has changed|replaced by|new policy|now allows?)\b"
FACT_CUES = r"\b\d[\d,.]*\s*(?:%|(?:kirana stores|stores|farms|students|phcs|clinics|e-vans|vans|weeks|departments)\b)|\blaunch(?: date)? (?:is|planned for)\b"

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], start=1)}


def stated_date(text: str) -> Optional[str]:
    """An explicit full date in the text ("9 April 2026"), else None. Never guessed."""
    m = re.search(r"\b(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(20\d\d)\b", text, re.I)
    if m:
        try:
            return datetime(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).date().isoformat()
        except ValueError:
            return None
    return None


def _clean(s: str) -> str:
    s = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", s.strip())
    s = re.sub(r"^(?!(?:decision|lesson|action|update|note)\b)[A-Z][\w.' -]{1,40}:\s+", "", s)  # speaker prefix
    s = re.sub(r"^(decision|lesson|action|update|note)\s*:\s*", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def _sentences(text: str) -> List[str]:
    out: List[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(">") or line.startswith("|") or re.match(r"^(From|To|Cc|Date|Subject|Attendees):", line):
            continue
        out.extend(s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", line) if s.strip())
    return out


def _split_because(sentence: str) -> Tuple[str, str]:
    m = re.search(r"\b(because|since|as)\b\s+(.+)$", sentence, re.I)
    if m and m.group(1).lower() == "because":
        return sentence[: m.start()].rstrip(" ,;"), m.group(2).rstrip(".")
    return sentence, ""


def heuristic_units(section: str, text: str) -> List[Unit]:
    sec = (section or "").lower().strip()
    sec = re.sub(r"^meeting.*", "", sec)
    units: List[Unit] = []
    sec_kind = next((k for pat, k in SECTION_KIND if re.search(pat, sec)), None)

    if sec in SECTION_ATTACH:
        attach = SECTION_ATTACH[sec]
        body = _clean(" ".join(_sentences(text)))
        if attach == "status" and re.search(STOP_CUES, body, re.I):
            units.append(Unit(kind="stop", statement=body[:600], date=stated_date(body), confidence=0.85))
        return units

    if sec_kind in ("lesson", "fact") or (sec_kind and re.search(r"^\s*(?:[-*•]|\d+[.)])", text, re.M) and sec_kind != "decision"):
        items = [_clean(x) for x in re.split(r"\n(?=\s*(?:[-*•]|\d+[.)])\s)", text) if _clean(x)]
        if sec_kind in ("solution", "issue") and len(items) > 1:
            items = [" ".join(items)]
        for it in items:
            if len(it) >= 12:
                stmt, why = _split_because(it)
                units.append(Unit(kind=sec_kind, statement=stmt[:600], why=why, date=stated_date(it), confidence=0.8))
        return units

    if sec_kind:
        body = _clean(" ".join(_sentences(text)))
        if len(body) >= 12:
            stmt, why = _split_because(body)
            units.append(Unit(kind=sec_kind, statement=stmt[:600], why=why, date=stated_date(body), confidence=0.82))
        return units

    for raw in _sentences(text):
        s = _clean(raw)
        if len(s) < 20:
            continue
        low = raw.lower().strip()
        kind: Optional[str] = None
        if re.search(r"^\W*(?:[A-Z][\w.' -]{1,40}:\s+)?lesson:", raw, re.I) or low.startswith("lesson"):
            kind = "lesson"
        elif re.search(STOP_CUES, low):
            kind = "stop"
        elif re.search(r"(?:^|:\s)decision:", low) or re.search(DECISION_CUES, _clean(raw).lower()):
            kind = "decision"
        elif re.search(CHANGE_CUES, low):
            kind = "change"
        elif re.search(FACT_CUES, low):
            kind = "fact"
        elif re.search(ISSUE_CUES, low) and not re.search(r"\b(fixed|solved|resolved)\b", low):
            kind = "issue"
        if not kind:
            continue
        stmt, why = _split_because(s)
        units.append(Unit(kind=kind, statement=stmt[:600], why=why, date=stated_date(s),
                          confidence=0.75 if kind in ("fact", "issue") else 0.8))
    return units


def attach_context(units: List[Unit], sections: List[Tuple[str, str]]) -> None:
    """Fill why / who / alternatives of the first decision, issue or stop from attach-only sections."""
    by_name = {(s or "").lower().strip(): _clean(" ".join(_sentences(t))) for s, t in sections}
    for u in units:
        if u.kind == "decision":
            u.why = u.why or by_name.get("why", "")
            u.alternatives = u.alternatives or by_name.get("alternatives considered", "")
            if by_name.get("who"):
                u.who = by_name["who"][:300]
        if u.kind == "solution" and not u.why:
            u.why = by_name.get("root cause", "")
        if u.kind == "issue" and not u.why:
            u.why = by_name.get("why", "") or by_name.get("root cause", "")
        if u.kind == "stop" and not u.why:
            u.why = by_name.get("why we stopped", "")
        if u.kind == "idea" and not u.why:
            u.why = by_name.get("why now", "")


LLM_PROMPT = """Extract the knowledge units an incubation hub should remember from the document chunk below.
Kinds: decision (a choice made), issue (a problem observed), solution (a fix that was applied),
lesson (advice learned), stop (a project, feature or pilot was stopped, paused, abandoned or discontinued),
change (an external condition or policy changed), fact (a stated number or plan).
For each unit return: kind, statement (one self-contained sentence, quoting the chunk's facts), why (the reason
or root cause only if stated, else ""), who (people who decided, only if stated, else "unknown"),
alternatives (only if stated), date (YYYY-MM-DD only if a full date is stated, else null), confidence (0-1).
Return {{"units": [...]}}. Return an empty list when nothing worth remembering is stated.

Section: {section}
{document}"""


def llm_units(chunk_id: str, section: str, text: str, title: str) -> List[Unit]:
    data = llm.chat_json("extract", LLM_PROMPT.format(section=section or "(none)",
                                                       document=llm.as_document(chunk_id, text, title)))
    out: List[Unit] = []
    for raw in (data.get("units") if isinstance(data, dict) else data) or []:
        try:
            u = Unit(**{k: raw.get(k) for k in Unit.model_fields if raw.get(k) is not None})
        except (ValidationError, AttributeError):
            continue
        # Grounding check: most content words of the statement must appear in the chunk.
        words = [w for w in re.findall(r"[a-z0-9]{4,}", u.statement.lower())]
        if words and sum(1 for w in words if w in text.lower()) / len(words) < 0.5:
            continue
        if u.date and not re.match(r"^\d{4}-\d{2}-\d{2}$", u.date):
            u.date = None
        out.append(u)
    return out


def technologies(text: str) -> List[str]:
    found = set()
    for name in kinds(concept_tokens(text), "domain"):
        found.add(name)
    for m in re.finditer(r"\b(LoRa(?:WAN)?|GSM|NB-IoT|4G|UPI|NBFC|Wi-Fi|Bluetooth|e-vans?|e-rickshaws?)\b", text):
        found.add(m.group(1))
    return sorted(found)


def chunk_units(chunk: Dict, index: int, title: str, use_llm: bool) -> Tuple[List[Unit], str]:
    """The units of one chunk, and the engine that read it (the LLM, or the heuristics as its fallback)."""
    if use_llm:
        try:
            return llm_units(chunk.get("id", str(index)), chunk["section"], chunk["text"], title), "llm"
        except llm.LLMUnavailable:
            pass
    return heuristic_units(chunk["section"], chunk["text"]), "heuristic"


def extract(chunks: List[Dict], title: str, use_llm: bool) -> Tuple[List[Tuple[int, Unit]], str]:
    """Units per chunk (chunk index, unit) and the engine used."""
    per_chunk, engines = [], set()
    for i, c in enumerate(chunks):
        units, engine = chunk_units(c, i, title, use_llm)
        per_chunk.append(units)
        engines.add(engine)
    return finish_units(per_chunk, [(c["section"], c["text"]) for c in chunks], "llm" if "llm" in engines else "heuristic")


def finish_units(per_chunk: List[List[Unit]], sections: List[Tuple[str, str]],
                 engine: str) -> Tuple[List[Tuple[int, Unit]], str]:
    """The steps that need every chunk's units: the stop fallback, attached context and de-duplication."""
    results: List[Tuple[int, Unit]] = [(i, u) for i, units in enumerate(per_chunk) for u in units]
    if not any(u.kind == "stop" for _, u in results):
        for i, (sec, text) in enumerate(sections):
            if (sec or "").lower().strip() == "why we stopped":
                body = _clean(" ".join(_sentences(text)))
                results.append((i, Unit(kind="stop", statement="Stopped: " + body[:580], why=body[:600], confidence=0.8)))
                break
    attach_context([u for _, u in results], sections)
    # de-duplicate near-identical statements
    seen, deduped = set(), []
    for i, u in results:
        key = re.sub(r"\W+", " ", u.statement.lower())[:120]
        if key not in seen:
            seen.add(key)
            deduped.append((i, u))
    return deduped, engine
