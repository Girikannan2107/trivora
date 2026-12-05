"""Learn: the hub's knowledge base, organised the way Zoho Learn organises one.

* **Spaces** – one per startup / venture (plus hub-wide spaces such as regulatory updates).
* **Articles** – every ingested document, readable in its original language and in English,
  with the memories extracted from it and how they evolved.
* **Lessons learned** – each space's decisions, rejections, fixes and constraint changes.
* **Courses** – ordered lessons built from memories, each with a knowledge check, and a
  learner's progress through them.
"""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from . import db
from .governance import audit_event

TYPE_LABELS = {"DECISION": "Decision", "REJECTED_DECISION": "Rejected", "PROBLEM_SOLUTION": "Problem → fix",
               "CONSTRAINT_CHANGE": "Constraint change"}


def _mem_public(m: Dict[str, Any]) -> Dict[str, Any]:
    m = dict(m)
    m.pop("embedding", None)
    return m


def spaces() -> List[Dict[str, Any]]:
    docs = db.rows(db.select(db.documents.c.id, db.documents.c.project_name, db.documents.c.team_name,
                             db.documents.c.doc_date, db.documents.c.original_language))
    mems = db.rows(db.select(db.memories.c.id, db.memories.c.project_name, db.memories.c.memory_type,
                             db.memories.c.status))
    open_cases = db.rows(db.select(db.proposals.c.source_memory_id).where(db.proposals.c.state.in_(["open", "need_info"])))
    mem_space = {m["id"]: m["project_name"] for m in mems}
    out: Dict[str, Dict[str, Any]] = {}
    for d in docs:
        sp = out.setdefault(d["project_name"], {"name": d["project_name"], "pods": set(), "articles": 0,
                                                 "memories": 0, "languages": set(), "updated": d["doc_date"],
                                                 "by_type": {k: 0 for k in TYPE_LABELS}, "revisit": 0,
                                                 "superseded": 0, "open_cases": 0, "courses": 0})
        sp["pods"].add(d["team_name"])
        sp["articles"] += 1
        sp["languages"].add(d["original_language"])
        sp["updated"] = max(sp["updated"], d["doc_date"])
    for m in mems:
        sp = out.get(m["project_name"])
        if not sp:
            continue
        sp["memories"] += 1
        sp["by_type"][m["memory_type"]] += 1
        sp["revisit"] += m["status"] == "REVOKED_CANDIDATE"
        sp["superseded"] += m["status"] == "SUPERSEDED"
    for p in open_cases:
        sp = out.get(mem_space.get(p["source_memory_id"], ""))
        if sp:
            sp["open_cases"] += 1
    for c in db.rows(db.select(db.courses.c.space)):
        if c["space"] in out:
            out[c["space"]]["courses"] += 1
    result = []
    for sp in out.values():
        sp["pods"] = sorted(sp["pods"])
        sp["languages"] = sorted(sp["languages"])
        result.append(sp)
    return sorted(result, key=lambda s: s["updated"], reverse=True)


def space(name: str) -> Dict[str, Any]:
    docs = db.rows(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.source_type,
                             db.documents.c.team_name, db.documents.c.author, db.documents.c.doc_date,
                             db.documents.c.original_language, db.documents.c.stage)
                   .where(db.documents.c.project_name == name).order_by(db.documents.c.doc_date.desc()))
    if not docs:
        raise HTTPException(404, f"No space called '{name}'.")
    mems = [_mem_public(m) for m in db.rows(db.select(db.memories).where(db.memories.c.project_name == name)
                                            .order_by(db.memories.c.memory_date))]
    ids = [m["id"] for m in mems]
    edges = db.rows(db.select(db.edges).where(db.edges.c.source_memory_id.in_(ids) | db.edges.c.target_memory_id.in_(ids))) if ids else []
    titles = {d["id"]: d["title"] for d in docs}
    for m in mems:
        m["doc_title"] = titles.get(m["document_id"], "")
    courses_ = [c for c in list_courses(None) if c["space"] == name]
    return {"name": name, "articles": docs, "memories": mems, "edges": edges,
            "lessons": {t: [m for m in mems if m["memory_type"] == t] for t in TYPE_LABELS}, "courses": courses_,
            "pods": sorted({d["team_name"] for d in docs})}


def article(doc_id: str) -> Dict[str, Any]:
    from .hipporag import retrieve

    d = db.one(db.select(db.documents).where(db.documents.c.id == doc_id))
    if not d:
        raise HTTPException(404, "No such article.")
    mems = [_mem_public(m) for m in db.rows(db.select(db.memories).where(db.memories.c.document_id == doc_id))]
    ids = [m["id"] for m in mems]
    edges = db.rows(db.select(db.edges).where(db.edges.c.source_memory_id.in_(ids) | db.edges.c.target_memory_id.in_(ids))) if ids else []
    other_ids = {e["source_memory_id"] for e in edges} | {e["target_memory_id"] for e in edges}
    others = {m["id"]: _mem_public(m) for m in db.rows(db.select(db.memories).where(db.memories.c.id.in_(other_ids)))} if other_ids else {}
    for e in edges:
        e["source"] = others.get(e["source_memory_id"])
        e["target"] = others.get(e["target_memory_id"])
    run = db.one(db.select(db.runs).where(db.runs.c.id == d["run_id"])) if d.get("run_id") else None
    related: List[Dict[str, Any]] = []
    if mems:
        try:
            res = retrieve(" ".join(m["summary"] for m in mems)[:800], top_k=12)
            seen = {doc_id}
            for mid, score in res.ranked:
                m = db.one(db.select(db.memories.c.document_id).where(db.memories.c.id == mid))
                if m and m["document_id"] not in seen:
                    seen.add(m["document_id"])
                    rd = db.one(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.project_name,
                                          db.documents.c.doc_date).where(db.documents.c.id == m["document_id"]))
                    if rd:
                        related.append({**rd, "score": score})
                if len(related) >= 4:
                    break
        except Exception:
            related = []
    return {**d, "memories": mems, "edges": edges, "run": run, "related": related}


# ---- courses ---------------------------------------------------------------

def _question(m: Dict[str, Any], pool: List[Dict[str, Any]]) -> Dict[str, Any]:
    verb = {"DECISION": "decide", "REJECTED_DECISION": "reject", "PROBLEM_SOLUTION": "fix",
            "CONSTRAINT_CHANGE": "see change"}[m["memory_type"]]
    stem = {
        "DECISION": f"Why did {m['project_name']} decide: “{m['summary']}”?",
        "REJECTED_DECISION": f"Why was this rejected at {m['project_name']}: “{m['summary']}”?",
        "PROBLEM_SOLUTION": f"What lay behind {m['project_name']}'s fix: “{m['summary']}”?",
        "CONSTRAINT_CHANGE": f"What does this change mean: “{m['summary']}”?",
    }[m["memory_type"]]
    distractors = [p["rationale_or_constraint"] for p in pool
                   if p["id"] != m["id"] and p["rationale_or_constraint"] != m["rationale_or_constraint"]]
    distractors.sort(key=lambda r: hashlib.sha256((m["id"] + r).encode()).hexdigest())
    options = [m["rationale_or_constraint"]] + distractors[:3]
    options.sort(key=lambda r: hashlib.sha256((r + m["id"]).encode()).hexdigest())
    return {"stem": stem, "verb": verb, "options": [{"id": hashlib.sha1(o.encode()).hexdigest()[:10], "text": o}
                                                    for o in options]}


def _correct_option(m: Dict[str, Any]) -> str:
    return hashlib.sha1(m["rationale_or_constraint"].encode()).hexdigest()[:10]


def _user_progress(username: Optional[str], course_id: str) -> Dict[str, Dict[str, Any]]:
    if not username:
        return {}
    return {p["lesson_id"]: p for p in db.rows(db.select(db.progress).where(
        (db.progress.c.username == username) & (db.progress.c.course_id == course_id)))}


def list_courses(username: Optional[str]) -> List[Dict[str, Any]]:
    out = []
    for c in db.rows(db.select(db.courses).order_by(db.courses.c.created_at.desc())):
        done = _user_progress(username, c["id"])
        n = len(c["lessons"] or [])
        out.append({**c, "lesson_count": n, "completed": len(done),
                    "percent": int(100 * len(done) / n) if n else 0,
                    "enrolled": db.count(db.progress, db.progress.c.course_id == c["id"])})
    return out


def course(course_id: str, username: Optional[str]) -> Dict[str, Any]:
    c = db.one(db.select(db.courses).where(db.courses.c.id == course_id))
    if not c:
        raise HTTPException(404, "No such course.")
    pool = [_mem_public(m) for m in db.rows(db.select(db.memories))]
    by_id = {m["id"]: m for m in pool}
    titles = {d["id"]: d["title"] for d in db.rows(db.select(db.documents.c.id, db.documents.c.title))}
    done = _user_progress(username, course_id)
    lessons = []
    for lesson in c["lessons"] or []:
        mems = [by_id[mid] for mid in lesson.get("memory_ids", []) if mid in by_id]
        for m in mems:
            m["doc_title"] = titles.get(m["document_id"], "")
            m["edges"] = db.rows(db.select(db.edges).where((db.edges.c.source_memory_id == m["id"]) |
                                                           (db.edges.c.target_memory_id == m["id"])))
            for e in m["edges"]:
                oid = e["source_memory_id"] if e["target_memory_id"] == m["id"] else e["target_memory_id"]
                o = by_id.get(oid)
                e["other"] = {k: v for k, v in o.items() if k != "edges"} if o else None
        quiz = _question(mems[0], pool) if mems else None
        prog = done.get(lesson["id"])
        lessons.append({**lesson, "memories": mems, "quiz": quiz, "completed": bool(prog),
                        "correct": prog["correct"] if prog else None})
    n = len(lessons)
    return {**c, "lessons": lessons, "completed": len(done), "percent": int(100 * len(done) / n) if n else 0}


def create_course(body: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    mems = db.rows(db.select(db.memories).where(db.memories.c.id.in_(body["memory_ids"])).order_by(db.memories.c.memory_date))
    if not mems:
        raise HTTPException(422, "Choose at least one memory for the course.")
    lessons = [{"id": f"L{i + 1}", "title": f"{TYPE_LABELS[m['memory_type']]}: {m['summary'][:90]}",
                "memory_ids": [m["id"]]} for i, m in enumerate(mems)]
    c = {"id": db.new_id(), "title": body["title"], "description": body.get("description", ""),
         "space": body.get("space"), "lessons": lessons, "created_by": user["username"], "created_at": db.iso()}
    db.insert_row(db.courses, c)
    audit_event(user["username"], user["role"], "Course created", c["title"], "", f"{len(lessons)} lessons")
    return c


def record_progress(course_id: str, lesson_id: str, answer: Optional[str], user: Dict[str, Any]) -> Dict[str, Any]:
    c = course(course_id, user["username"])
    lesson = next((lsn for lsn in c["lessons"] if lsn["id"] == lesson_id), None)
    if not lesson:
        raise HTTPException(404, "No such lesson.")
    correct = None
    if answer and lesson["memories"]:
        correct = answer == _correct_option(lesson["memories"][0])
    existing = db.one(db.select(db.progress).where((db.progress.c.username == user["username"]) &
                                                   (db.progress.c.course_id == course_id) &
                                                   (db.progress.c.lesson_id == lesson_id)))
    if existing:
        db.execute(db.update(db.progress).where(db.progress.c.id == existing["id"]).values(
            correct=correct if correct is not None else existing["correct"]))
    else:
        db.insert_row(db.progress, {"username": user["username"], "course_id": course_id, "lesson_id": lesson_id,
                                    "completed_at": db.iso(), "correct": correct})
    answer_text = lesson["memories"][0]["rationale_or_constraint"] if lesson["memories"] else ""
    return {"correct": correct, "explanation": answer_text, "course": course(course_id, user["username"])}
