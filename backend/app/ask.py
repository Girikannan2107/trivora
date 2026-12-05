"""Ask Echo: grounded answers with citations, over only what the asker may read.

1. follow-up rewrite — a short follow-up ("why did they switch?") is rewritten into a standalone
   question using the previous turn (LLM when configured, else by carrying over its key terms)
2. hybrid retrieval in the asker's scope (optionally "as of" a date, or one startup)
3. evidence check — if the best passage does not cover enough of the question, Echo says it does
   not have enough evidence instead of guessing
4. answer — the LLM writes from numbered passages and must cite them; citations are checked
   against the passages supplied (invalid ones are dropped; no valid citation → extractive answer).
   Without an LLM, Echo answers extractively: the best sentences of the best passages, cited.
5. memory notes — when a cited decision was later superseded (and the newer one is visible), the
   answer says so and cites the newer record too.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from . import access, db, llm, retrieval
from .governance import setting
from .tracking import tracked

FOLLOWUP_CUE = re.compile(r"^(and|but|so|why|how|what about|who|when|did|does|is|was|were)\b|\b(it|they|them|that|"
                          r"this|those|their|he|she)\b", re.I)
NO_EVIDENCE = ("I don't have enough evidence in the documents you can access to answer that. "
               "Try naming the startup, the decision or the problem, or upload the document that records it.")


def _settings() -> Dict[str, Any]:
    return {k: setting(k) for k in ("ppr_damping", "passage_node_weight", "linking_top_k")}


# ---- conversations -------------------------------------------------------------

def conversations(user: Dict[str, Any]) -> List[Dict[str, Any]]:
    return db.rows(db.select(db.conversations).where(db.conversations.c.username == user["username"])
                   .order_by(db.conversations.c.updated_at.desc()).limit(50))


def conversation(user: Dict[str, Any], conv_id: str) -> Dict[str, Any]:
    c = db.one(db.select(db.conversations).where(db.and_(db.conversations.c.id == conv_id,
                                                         db.conversations.c.username == user["username"])))
    if not c:
        raise HTTPException(404, "Not found.")
    c["messages"] = db.rows(db.select(db.messages).where(db.messages.c.conversation_id == conv_id)
                            .order_by(db.messages.c.created_at))
    return c


def delete_conversation(user: Dict[str, Any], conv_id: str) -> None:
    conversation(user, conv_id)
    db.execute(db.delete(db.messages).where(db.messages.c.conversation_id == conv_id))
    db.execute(db.delete(db.conversations).where(db.conversations.c.id == conv_id))


# ---- rewrite -------------------------------------------------------------------

def rewrite(question: str, previous: Optional[str], scope_key: str) -> str:
    if not previous or len(question.split()) > 14 or not FOLLOWUP_CUE.search(question):
        return question
    if llm.enabled():
        try:
            out = llm.chat("rewrite", "Rewrite the follow-up question as one standalone question, using the previous "
                                      "question only for missing names. Reply with the question only.\n\n"
                                      f"Previous question: {previous}\nFollow-up: {question}",
                           scope_key=scope_key, max_tokens=80)
            out = out.strip().strip('"').splitlines()[0] if out.strip() else ""
            if 8 <= len(out) <= 300:
                return out
        except llm.LLMUnavailable:
            pass
    carry = [w for w in re.findall(r"\b[A-Z][A-Za-z]+(?:\s[A-Z][a-z]+)?\b", previous)
             if w.lower() not in ("what", "why", "who", "how", "when", "which", "did", "does", "is", "the")]
    terms = retrieval.content_terms(previous)
    return f"{question} ({' '.join(dict.fromkeys(carry + terms[:6]))})"


# ---- answer ----------------------------------------------------------------------

def _sentences(text: str) -> List[str]:
    lines = [ln.strip(" -*•#\t") for ln in text.splitlines() if ln.strip() and not ln.strip().startswith(">")]
    out: List[str] = []
    for ln in lines:
        if re.match(r"^(From|To|Date|Subject|Content-Type):", ln):
            continue
        ln = re.sub(r"\b(Dr|Mr|Ms|Mrs|Prof|St|No)\.\s", r"\1§ ", ln)  # keep "Dr. Arun" in one sentence
        out.extend(s.strip().replace("§", ".") for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", ln)
                   if len(s.strip()) > 15)
    return out


def _best_sentences(text: str, weights: Dict[str, float], n: int = 2) -> List[str]:
    scored = []
    for i, s in enumerate(_sentences(text)):
        if s.rstrip().endswith("?"):  # a heading or open question, not a statement of fact
            continue
        toks = set(retrieval.tokenize(s))
        score = sum(w for t, w in weights.items() if t in toks)
        if score > 0:
            scored.append((score, i, s))
    top = sorted(scored, key=lambda x: (-x[0], x[1]))[:n]
    return [s for _, _, s in sorted(top, key=lambda x: x[1])]


def _citation(n: int, hit: Dict[str, Any]) -> Dict[str, Any]:
    return {"n": n, "chunk_id": hit["chunk_id"], "document_id": hit["document_id"], "title": hit["title"],
            "section": hit["section"], "page": hit["page"], "startup": hit["startup"], "date": hit["date"],
            "visibility": hit["visibility"], "text": hit["text"], "score": hit["score"], "signals": hit["signals"]}


def _memory_notes(scope: access.Scope, hits: List[Dict[str, Any]], as_of: Optional[str]) -> List[Tuple[str, str, str, Dict]]:
    """(newer statement, older statement, date, newer chunk hit) for cited decisions that were later superseded."""
    chunk_ids = [h["chunk_id"] for h in hits]
    mems = access.memories(scope, where=[db.memories.c.chunk_id.in_(chunk_ids), db.memories.c.status == "superseded"])
    notes = []
    for m in mems:
        if as_of and m["invalid_at"] and m["invalid_at"] > as_of:
            continue
        for e in access.edges(scope, where=[db.edges.c.relation == "supersedes", db.edges.c.target_id == m["id"]]):
            newer = access.memory(scope, e["source_id"])
            try:
                c = access.chunk(scope, newer["chunk_id"])
            except HTTPException:
                continue
            d = access.document(scope, c["document_id"])
            notes.append((newer["statement"], m["statement"], newer["valid_from"] or "date unknown",
                          {"chunk_id": c["id"], "document_id": d["id"], "title": d["title"], "section": c["section"],
                           "page": c["page"], "startup": d["startup"], "date": d["doc_date"],
                           "visibility": d["visibility"], "text": c["text"], "score": 0.0,
                           "signals": {"memory": "supersedes"}}))
    return notes


ANSWER_PROMPT = """Answer the question for a member of a college incubation hub using ONLY the numbered passages.
Cite every claim with the passage number in square brackets, like [1] or [2][3]. Prefer the newest record when records
disagree and say that an older one was replaced. If the passages do not answer the question, say so plainly.
Keep it under 160 words. Do not mention passages that you did not use.{as_of}

Question: {question}

{passages}"""


def _llm_answer(question: str, cites: List[Dict[str, Any]], scope_key: str, as_of: Optional[str]) -> Optional[str]:
    if not llm.enabled():
        return None
    passages = "\n\n".join(f"[{c['n']}] " + llm.as_document(c["chunk_id"], c["text"], c["title"], c["date"] or "")
                           for c in cites)
    try:
        text = llm.chat("answer", ANSWER_PROMPT.format(
            question=question, passages=passages,
            as_of=f"\nAnswer as of {as_of}: ignore anything dated after it." if as_of else ""),
            scope_key=scope_key, max_tokens=500)
    except llm.LLMUnavailable:
        return None
    used = {int(n) for n in re.findall(r"\[(\d+)\]", text)}
    valid = {c["n"] for c in cites}
    if not used or not used <= valid:
        text = re.sub(r"\[(\d+)\]", lambda m: m.group(0) if int(m.group(1)) in valid else "", text)
        if not (used & valid):
            return None
    return text.strip()


INTENTS = [
    (r"\bwhy\b|\breason\b", ("decision", "stop", "issue", "change")),
    (r"\bhow did\b|\bfix(ed)?\b|\bsolve[d]?\b|\bsolution\b|\bresolve", ("solution", "lesson")),
    (r"\bstop(ped)?\b|\babandon|\bdiscontinu|\bpause|\bdead\b|\bfail", ("stop", "lesson")),
    (r"\blesson|\blearn", ("lesson",)),
    (r"\bdecid|\bdecision|\bchoose|\bchose|\bswitch", ("decision",)),
    (r"\bhow many\b|\bwhen\b|\bnumber\b|\bdate\b|\bpilot\b", ("fact", "decision")),
    (r"\bchanged?\b|\bpolicy\b|\bsubsid", ("change",)),
]


def _intent(question: str) -> List[str]:
    out: List[str] = []
    for pat, ks in INTENTS:
        if re.search(pat, question, re.I):
            out.extend(k for k in ks if k not in out)
    return out


def _clean_sentence_ok(s: str) -> bool:
    return not re.search(r"sample data|fictional", s, re.I) and not (len(s) < 90 and " — " in s and not s.endswith("."))


def _chunk_for(scope: access.Scope, doc_id: str, text: str) -> Optional[str]:
    key = re.sub(r"\s+", " ", text)[:50].lower()
    for c in access.chunks(scope, where=[db.chunks.c.document_id == doc_id]):
        if key and key in re.sub(r"\s+", " ", c["text"]).lower():
            return c["id"]
    return None


def _extractive(scope: access.Scope, question: str, res: retrieval.Result, cites: List[Dict[str, Any]],
                as_of: Optional[str]) -> str:
    """Answer from the organisational memory first (decisions with their reasons, fixes, stops, lessons
    of the retrieved documents), then from the best sentences of the best passages. Every line is cited."""
    weights = {t: 1.0 for t in res.query_terms}
    intent = _intent(question)
    rank_of_doc: Dict[str, int] = {}
    for i, c in enumerate(cites):
        rank_of_doc.setdefault(c["document_id"], i)
    named = [r["name"] for r in db.rows(db.select(db.startups.c.name))
             if re.search(rf"\b{re.escape(r['name'])}\b", question, re.I)]
    if named:  # a question about a startup is answered from that startup's records first
        rank_of_doc = {d: (r if any(c["document_id"] == d and c["startup"] in named for c in cites) else r + 10)
                       for d, r in rank_of_doc.items()}
    top_docs = sorted(rank_of_doc, key=rank_of_doc.get)[:3]
    mems = access.memories(scope, where=[db.memories.c.document_id.in_(top_docs),
                                         db.memories.c.status != "revoked"])
    if named:
        mems = [m for m in mems if m["startup"] in named] or mems
    scored = []
    for m in mems:
        toks = set(retrieval.tokenize(f"{m['statement']} {m['why']}"))
        overlap = sum(w for t, w in weights.items() if t in toks)
        bonus = (2.0 - 0.3 * intent.index(m["kind"])) if m["kind"] in intent else 0.0
        if m["kind"] == "decision" and "why" in intent[:1] and m["why"]:
            bonus += 1.0
        score = overlap + bonus - 0.5 * min(rank_of_doc.get(m["document_id"], 3), 6)
        if score > 1.0 and not (as_of and m["valid_from"] and m["valid_from"] > as_of):
            scored.append((score, m))
    scored.sort(key=lambda x: -x[0])
    parts: List[str] = []
    used_chunks = set()

    def cite_n(chunk_id: Optional[str]) -> Optional[int]:
        if not chunk_id:
            return None
        for c in cites:
            if c["chunk_id"] == chunk_id:
                return c["n"]
        try:
            ch = access.chunk(scope, chunk_id)
        except HTTPException:
            return None
        d = access.document(scope, ch["document_id"])
        cites.append(_citation(len(cites) + 1, {"chunk_id": ch["id"], "document_id": d["id"], "title": d["title"],
                                                 "section": ch["section"], "page": ch["page"], "startup": d["startup"],
                                                 "date": d["doc_date"], "visibility": d["visibility"],
                                                 "text": ch["text"], "score": 0.0, "signals": {"memory": "unit"}}))
        return cites[-1]["n"]

    for _, m in scored[:3]:
        n = cite_n(m["chunk_id"])
        if n is None:
            continue
        used_chunks.add(m["chunk_id"])
        who = f"{m['startup'] or 'Hub'} ({m['valid_from'] or 'date unknown'})"
        label = {"decision": "Decision", "solution": "Fix", "stop": "Stopped", "lesson": "Lesson", "issue": "Problem",
                 "change": "Change", "fact": "Recorded", "idea": "Idea"}.get(m["kind"], m["kind"].title())
        line = f"{label} — {who}: {m['statement'].rstrip('.')}." + f" [{n}]"
        if m["why"] and m["why"] != "unknown" and m["why"][:40] not in m["statement"]:
            wn = cite_n(_chunk_for(scope, m["document_id"], m["why"])) or n
            line += f" Why: {m['why'].rstrip('.')}." + (f" [{wn}]" if wn != n else "")
        if m["status"] == "superseded" and not (as_of and m["invalid_at"] and m["invalid_at"] > as_of):
            line += " (Later superseded — see below.)"
        parts.append(line)
    covered_docs = {m["document_id"] for _, m in scored[:3]}
    pool = []
    for c in cites[:6]:
        if c["chunk_id"] in used_chunks:
            continue
        focus = 1.0 if (named and c["startup"] in named) else 0.0
        for sent in _best_sentences(c["text"], weights, n=2):
            if _clean_sentence_ok(sent):
                toks = set(retrieval.tokenize(sent))
                pool.append((sum(w for t, w in weights.items() if t in toks) + focus - 0.1 * c["n"], c, sent))
    pool.sort(key=lambda x: -x[0])
    taken = set()
    top_score = pool[0][0] if pool else 0.0
    for score, c, sent in pool:
        if parts and score < 0.7 * top_score:
            break
        if len(parts) >= 3 or (len(parts) >= 2 and c["document_id"] in covered_docs) or c["chunk_id"] in taken:
            continue
        if sent.rstrip(".")[:60] in "\n".join(parts):  # already said by a memory line above
            continue
        taken.add(c["chunk_id"])
        who = f"{c['startup'] or 'Hub'} ({c['date'] or 'date unknown'})"
        parts.append(f"{who}: {sent} [{c['n']}]")
    return "\n\n".join(parts)


def _followups(question: str, cites: List[Dict[str, Any]]) -> List[str]:
    startups = [c["startup"] for c in cites if c["startup"]]
    out = []
    if startups:
        s = startups[0]
        out += [f"What did {s} decide, and why?", f"Who can I talk to at {s}?"]
    if not re.search(r"\bwhy\b", question, re.I):
        out.append("Why was that decided?")
    out.append("Has any other startup faced this?")
    return list(dict.fromkeys(out))[:3]


def ask(user: Dict[str, Any], question: str, conversation_id: Optional[str] = None, as_of: Optional[str] = None,
        startup: Optional[str] = None, baseline: bool = False, save: bool = True) -> Dict[str, Any]:
    question = (question or "").strip()
    if len(question) < 3:
        raise HTTPException(400, "Ask a question.")
    if len(question) > 1000:
        raise HTTPException(400, "Keep the question under 1,000 characters.")
    scope = access.scope_of(user)
    previous = None
    if conversation_id and save:
        conv = conversation(user, conversation_id)
        prev_q = [m for m in conv["messages"] if m["role"] == "user"]
        previous = prev_q[-1]["content"] if prev_q else None
    with tracked("retrieval", f"Ask · {question[:80]}", user["username"],
                 params={"scope": scope.key if not scope.all_access else "all", "as_of": as_of or "",
                         "startup": startup or "", "baseline": baseline}) as run:
        with run.step("rewrite") as st:
            standalone = rewrite(question, previous, scope.key)
            st["detail"] = standalone if standalone != question else "not a follow-up"
        with run.step("retrieve") as st:
            res = retrieval.search(scope, standalone, top_k=int(setting("top_k")), baseline=baseline,
                                   only_startups=[startup] if startup else None, before=as_of, settings=_settings())
            hits = [h.public() for h in res.hits]
            st["detail"] = res.mode
            st["counts"] = {"hits": len(hits), **res.stats}
        min_cov = float(setting("evidence_min_coverage"))
        best_cov = max((h["signals"]["coverage"] for h in hits), default=0.0)
        n_terms = len(res.query_terms)
        best_hits = max((round(h["signals"]["coverage"] * n_terms) for h in hits), default=0)
        enough = bool(hits) and best_cov >= min_cov and best_hits >= min(2, n_terms)
        with run.step("evidence") as st:
            st["detail"] = f"best coverage {best_cov:.2f} (need {min_cov:.2f})"
            st["status"] = "completed" if enough else "insufficient"
        cites = [_citation(i + 1, h) for i, h in enumerate(hits)] if enough else []
        engine = "none"
        answer = NO_EVIDENCE
        if enough:
            notes = _memory_notes(scope, hits, as_of)
            for _, _, _, newer in notes:
                if newer["chunk_id"] not in {c["chunk_id"] for c in cites}:
                    cites.append(_citation(len(cites) + 1, newer))
            with run.step("answer") as st:
                text = _llm_answer(standalone, cites, scope.key, as_of)
                engine = "llm" if text else "extractive"
                if not text:
                    text = _extractive(scope, standalone, res, cites, as_of)
                for new_st, old_st, when, newer in notes:
                    n = next(c["n"] for c in cites if c["chunk_id"] == newer["chunk_id"])
                    old = old_st if len(old_st) <= 90 else old_st[:87] + "…"
                    if new_st[:60] in text:  # newer decision already in the answer: just flag the old one
                        text += f"\n\nNote: the earlier decision (“{old}”) was superseded on {when} by the decision above. [{n}]"
                    else:
                        text += f"\n\nNote: the earlier decision (“{old}”) was superseded on {when}: {new_st} [{n}]"
                answer = text or NO_EVIDENCE
                st["detail"] = engine
            used = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
            cites = [c for c in cites if c["n"] in used]
        run.log_metrics({"hits": len(hits), "citations": len(cites), "best_coverage": best_cov,
                         "evidence": 1.0 if enough else 0.0})
        run_id = run.id
    result = {"answer": answer, "citations": cites, "question": question, "rewritten": standalone,
              "mode": res.mode, "engine": engine, "enough_evidence": enough,
              "linked_phrases": res.linked_phrases, "expanded_concepts": res.expanded_concepts,
              "followups": _followups(standalone, cites) if enough else [], "as_of": as_of, "run_id": run_id,
              "latency_ms": res.latency_ms}
    if save:
        now = db.iso()
        if not conversation_id:
            conversation_id = db.new_id()
            db.insert_row(db.conversations, {"id": conversation_id, "username": user["username"],
                                             "title": question[:120], "created_at": now, "updated_at": now})
        else:
            db.execute(db.update(db.conversations).where(db.conversations.c.id == conversation_id)
                       .values(updated_at=now))
        db.insert_row(db.messages, {"id": db.new_id(), "conversation_id": conversation_id, "role": "user",
                                    "content": question, "meta": {"as_of": as_of, "startup": startup},
                                    "created_at": now})
        db.insert_row(db.messages, {"id": db.new_id(), "conversation_id": conversation_id, "role": "assistant",
                                    "content": answer, "meta": {k: v for k, v in result.items() if k != "answer"},
                                    "created_at": db.iso()})
    result["conversation_id"] = conversation_id
    return result
