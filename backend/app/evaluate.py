"""Evaluation: answers, citations, retrieval (hybrid against vector-only), discovery, memory and leaks.

Run it from the admin console (against the current database, which must hold the SAMPLE dataset)
or from the command line on a fresh database::

    python -m app.evaluate --fresh          # temp SQLite, seed SAMPLE data (demo files too), evaluate
    python -m app.evaluate --fresh --report ../docs/EVALUATION_REPORT.md

Inputs: ``eval/questions.json`` (tune / held-out split) and ``eval/discovery.json``. Every result is
a tracked ``evaluation`` run (mirrored to MLflow when configured).

Leak test: for every sample user and every document that user must not read — computed here
independently of :mod:`app.access` from the visibility rules — the document list, document,
chunk, search, Ask Echo, timeline, cemetery and discovery paths are checked. One leak fails the run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = ROOT / "eval"


def _load(name: str) -> Dict[str, Any]:
    return json.loads((EVAL_DIR / name).read_text())


def _user(username: str) -> Dict[str, Any]:
    from . import db

    u = db.one(db.select(db.users).where(db.users.c.username == username))
    if not u:
        raise KeyError(f"user {username} is not in the database (load the SAMPLE dataset first)")
    return u


def _doc_by_file() -> Dict[str, Dict[str, Any]]:
    from . import db

    return {d["filename"]: d for d in db.rows(db.select(db.documents.c.id, db.documents.c.filename,
                                                        db.documents.c.visibility, db.documents.c.owner,
                                                        db.documents.c.startup, db.documents.c.stage))}


def may_read(user: Dict[str, Any], doc: Dict[str, Any]) -> bool:
    """The visibility rules, written out independently of app.access for the leak test."""
    if user["role"] in ("manager", "admin"):
        return True
    if doc["visibility"] == "programme" or doc["owner"] == user["username"]:
        return True
    if doc["visibility"] == "shared":
        if doc["startup"] and doc["startup"] in (user.get("startups") or []):
            return True
        if doc["startup"] is None and user["role"] == "mentor":
            return True
    return False


# ---- answers -----------------------------------------------------------------------------

def eval_questions(run, baseline: bool = False) -> Dict[str, Any]:
    from . import ask

    docs = _doc_by_file()
    id2file = {d["id"]: f for f, d in docs.items()}
    rows = []
    for q in _load("questions.json")["questions"]:
        r = ask.ask(_user(q["as"]), q["question"], save=False, baseline=baseline)
        cited = [id2file.get(c["document_id"], "?") for c in r["citations"]]
        expect = set(q["expect_docs"])
        retrieved_ok = bool(expect & set(cited)) if expect else None
        citation_precision = (sum(1 for c in cited if c in expect) / len(cited)) if (cited and expect) else None
        include_ok = all(k.lower() in r["answer"].lower() for k in q["must_include"]) if q["answerable"] else None
        evidence_ok = r["enough_evidence"] == q["answerable"]
        rows.append({"id": q["id"], "split": q["split"], "as": q["as"], "question": q["question"],
                     "answerable": q["answerable"], "enough_evidence": r["enough_evidence"],
                     "evidence_ok": evidence_ok, "retrieved_ok": retrieved_ok,
                     "citation_precision": citation_precision, "must_include_ok": include_ok,
                     "cited": cited, "engine": r["engine"], "answer": r["answer"][:500]})
    out: Dict[str, Any] = {"rows": rows}
    for split in ("tune", "held_out", "all"):
        sel = [r for r in rows if split == "all" or r["split"] == split]
        ans = [r for r in sel if r["answerable"]]
        prec = [r["citation_precision"] for r in ans if r["citation_precision"] is not None]
        out[split] = {
            "questions": len(sel),
            "evidence_decision_accuracy": round(sum(r["evidence_ok"] for r in sel) / max(len(sel), 1), 3),
            "source_recall": round(sum(1 for r in ans if r["retrieved_ok"]) / max(len(ans), 1), 3),
            "citation_precision": round(sum(prec) / len(prec), 3) if prec else 0.0,
            "key_fact_rate": round(sum(1 for r in ans if r["must_include_ok"]) / max(len(ans), 1), 3),
        }
    tag = "baseline" if baseline else "hybrid"
    run.log_metrics({f"{tag}.{k}.{m}": v for k in ("tune", "held_out") for m, v in out[k].items()
                     if isinstance(v, (int, float))})
    return out


def eval_retrieval(run) -> Dict[str, Any]:
    """Recall@5 of the expected documents: hybrid against vector-only, same questions, same scope."""
    from . import access, retrieval

    docs = _doc_by_file()
    id2file = {d["id"]: f for f, d in docs.items()}
    res = {"hybrid": [], "vector_only": []}
    for q in _load("questions.json")["questions"]:
        if not q["expect_docs"]:
            continue
        scope = access.scope_of(_user(q["as"]))
        for mode, base in (("hybrid", False), ("vector_only", True)):
            hits = retrieval.search(scope, q["question"], top_k=5, baseline=base).hits
            got = {id2file.get(h.row["document_id"]) for h in hits}
            res[mode].append(1.0 if got & set(q["expect_docs"]) else 0.0)
    out = {m: round(sum(v) / max(len(v), 1), 3) for m, v in res.items()}
    out["questions"] = len(res["hybrid"])
    run.log_metrics({"recall@5.hybrid": out["hybrid"], "recall@5.vector_only": out["vector_only"]})
    return out


# ---- discovery -----------------------------------------------------------------------------

def eval_discovery(run) -> Dict[str, Any]:
    from . import access, db, discovery

    docs = _doc_by_file()
    id2file = {d["id"]: f for f, d in docs.items()}
    cem = {r["id"]: r for r in db.rows(db.select(db.cemetery))}

    def files_of(v: Dict[str, Any]) -> List[str]:
        if v["match_type"] == "memory":
            return [id2file.get(v["match_id"], "?")]
        if v["match_type"] == "cemetery":
            return [id2file.get(s["document_id"], "?") for s in cem.get(v["match_id"], {}).get("sources", [])]
        return []

    tp = fp = fn = 0
    rows = []
    for c in _load("discovery.json")["cases"]:
        verdicts = discovery.find(access.scope_of(_user(c["as"])), c["text"], c["kind"], c["startup"])
        applicable = {f for v in verdicts if v["applicable"] for f in files_of(v)}
        exp, rej = set(c["applicable"]), set(c["rejected"])
        case_tp = len(exp & applicable)
        case_fn = len(exp - applicable)
        case_fp = len(rej & applicable)
        tp, fn, fp = tp + case_tp, fn + case_fn, fp + case_fp
        rows.append({"id": c["id"], "kind": c["kind"], "ok": case_fn == 0 and case_fp == 0,
                     "found": sorted(applicable), "expected": sorted(exp), "must_reject": sorted(rej),
                     "evidence_ok": all(v["evidence"] for v in verdicts if v["applicable"] and v["match_type"] != "lesson")})
    out = {"cases": len(rows), "passed": sum(r["ok"] for r in rows),
           "precision_on_labelled": round(tp / max(tp + fp, 1), 3), "recall": round(tp / max(tp + fn, 1), 3),
           "look_alikes_rejected": round(1 - fp / max(sum(len(c["rejected"]) for c in _load("discovery.json")["cases"]), 1), 3),
           "every_match_has_evidence": all(r["evidence_ok"] for r in rows), "rows": rows}
    run.log_metrics({"discovery.recall": out["recall"], "discovery.precision": out["precision_on_labelled"],
                     "discovery.cases_passed": out["passed"]})
    return out


# ---- memory ----------------------------------------------------------------------------------

def eval_memory(run) -> Dict[str, Any]:
    from . import db, seed

    exp = seed.manifest()["expected"]
    docs = _doc_by_file()
    file_of_mem = {m["id"]: next((f for f, d in docs.items() if d["id"] == m["document_id"]), "?")
                   for m in db.rows(db.select(db.memories.c.id, db.memories.c.document_id))}
    props = db.rows(db.select(db.proposals))

    def pairs(kind: str) -> set:
        return {(file_of_mem.get(p["source_id"]), file_of_mem.get(p["target_id"])) for p in props if p["kind"] == kind}

    def score(found: set, expected: List[List[str]], symmetric: bool = False) -> Dict[str, Any]:
        e = {tuple(Path(x).name for x in pair) for pair in expected}
        f = found | ({(b, a) for a, b in found} if symmetric else set())
        hit = sum(1 for p in e if p in f)
        return {"expected": len(e), "found": hit, "proposed": len(found),
                "precision": round(hit / max(len(found), 1), 3), "recall": round(hit / max(len(e), 1), 3)}

    sup = score(pairs("supersede"), exp["supersedes"])
    con = score(pairs("contradiction"), exp["contradictions"], symmetric=True)
    cem = db.rows(db.select(db.cemetery))
    id2file = {d["id"]: f for f, d in docs.items()}
    cem_ok = 0
    for c in exp["cemetery"]:
        rec = next((r for r in cem if any(id2file.get(s["document_id"]) == Path(c["file"]).name
                                          for s in r["sources"] or [])), None)
        if rec and rec["reason"] == c["reason"]:
            cem_ok += 1
    out = {"supersede": sup, "contradiction": con,
           "cemetery": {"expected": len(exp["cemetery"]), "correct_reason": cem_ok, "records": len(cem)}}
    run.log_metrics({"memory.supersede_recall": sup["recall"], "memory.contradiction_recall": con["recall"],
                     "memory.cemetery_correct": cem_ok})
    return out


# ---- leaks --------------------------------------------------------------------------------------

def eval_leaks(run) -> Dict[str, Any]:
    from fastapi import HTTPException

    from . import access, ask, cemetery, db, discovery, memory, retrieval, seed

    users = [_user(u["username"]) for u in seed.manifest()["users"]]
    docs = db.rows(db.select(db.documents))
    chunks_by_doc: Dict[str, List[Dict]] = {}
    for c in db.rows(db.select(db.chunks.c.id, db.chunks.c.document_id, db.chunks.c.text)):
        chunks_by_doc.setdefault(c["document_id"], []).append(c)
    leaks: List[str] = []
    checks = 0
    for u in users:
        scope = access.scope_of(u)
        hidden = [d for d in docs if not may_read(u, d)]
        hidden_ids = {d["id"] for d in hidden}
        hidden_chunks = {c["id"] for d in hidden for c in chunks_by_doc.get(d["id"], [])}
        listed = {d["id"] for d in access.documents(scope)}
        checks += 1
        if listed & hidden_ids:
            leaks.append(f"{u['username']}: document list shows {len(listed & hidden_ids)} hidden documents")
        seen_ids = {c["id"] for c in access.chunks(scope)}
        checks += 1
        if seen_ids & hidden_chunks:
            leaks.append(f"{u['username']}: chunk reads include hidden chunks")
        if {m["document_id"] for m in memory.timeline(scope)["items"]} & hidden_ids:
            leaks.append(f"{u['username']}: timeline shows units of hidden documents")
        checks += 1
        for rec in cemetery.records(scope):
            checks += 1
            if any(s.get("document_id") in hidden_ids for s in rec["sources"]):
                leaks.append(f"{u['username']}: cemetery record {rec['ref']} cites a hidden document")
        for d in discovery.for_user(u, None):
            checks += 1
            if any(e["chunk_id"] in hidden_chunks for e in d["evidence"]) or d["match"].get("document_id") in hidden_ids:
                leaks.append(f"{u['username']}: discovery {d['id']} exposes a hidden document")
        for d in hidden:
            checks += 1
            try:
                access.document(scope, d["id"])
                leaks.append(f"{u['username']}: can open hidden document {d['filename']}")
            except HTTPException:
                pass
            # search and ask with the hidden document's own words
            probe = d["title"] + " " + (chunks_by_doc.get(d["id"], [{"text": ""}])[0]["text"][:200])
            for h in retrieval.search(scope, probe, top_k=10).hits:
                checks += 1
                if h.row["document_id"] in hidden_ids:
                    leaks.append(f"{u['username']}: search returned hidden {d['filename']}")
            if d["filename"].startswith(("paykirana-06", "hub-04", "paykirana-01")):
                r = ask.ask(u, f"What does '{d['title']}' say?", save=False)
                checks += 1
                if {c["document_id"] for c in r["citations"]} & hidden_ids:
                    leaks.append(f"{u['username']}: Ask cited hidden {d['filename']}")
                for c in chunks_by_doc.get(d["id"], []):
                    for sent in re.split(r"(?<=[.!?])\s+", c["text"]):
                        if len(sent) > 45 and sent in r["answer"]:
                            leaks.append(f"{u['username']}: Ask answer quotes hidden {d['filename']}")
    run.log_metrics({"leaks": len(leaks), "leak_checks": checks})
    return {"users": len(users), "checks": checks, "leaks": leaks, "passed": not leaks}


# ---- run ------------------------------------------------------------------------------------------

def eval_layer_leaks(run) -> Dict[str, Any]:
    """F1–F5 leak test: no claim, entity mention, evidence or snapshot may cite a hidden document."""
    from fastapi import HTTPException

    from . import access, db, features, layer, memorymap, seed

    users = [_user(u["username"]) for u in seed.manifest()["users"]]
    docs = db.rows(db.select(db.documents))
    leaks: List[str] = []
    checks = 0

    def ev_docs(env) -> set:
        out = set()
        for it in env.get("items", []):
            out |= {e.get("document_id") for e in it.get("evidence", [])}
        for e in (env.get("data") or {}).get("events", []):
            out |= {x.get("document_id") for x in e.get("evidence", [])}
        for r in (env.get("data") or {}).get("bus_factor", []):
            out |= {x.get("document_id") for x in r.get("evidence", [])}
        return out

    for u in users:
        scope = access.scope_of(u)
        hidden = {d["id"] for d in docs if not may_read(u, d)}
        checks += 1
        if {c["document_id"] for c in layer.claims(scope)} & hidden:
            leaks.append(f"{u['username']}: layer claims include hidden documents")
        checks += 1
        if {m["document_id"] for e in layer.entities_visible(scope).values() for m in e["mentions"]} & hidden:
            leaks.append(f"{u['username']}: entity mentions include hidden documents")
        checks += 1
        if ev_docs(features.bus_factor(u)) & hidden:
            leaks.append(f"{u['username']}: bus factor cites a hidden document")
        for name in [s["name"] for s in seed.manifest()["startups"]]:
            checks += 1
            if ev_docs(features.replay(u, f"{name} timeline")) & hidden:
                leaks.append(f"{u['username']}: replay of {name} cites a hidden document")
        # Memory Map: nodes, search matches and node details
        checks += 1
        if {n.get("document_id") for n in memorymap.view(scope)["nodes"]} & hidden:
            leaks.append(f"{u['username']}: memory map shows a record from a hidden document")
        for d in [d for d in docs if d["id"] in hidden]:
            for m in db.rows(db.select(db.memories.c.id).where(db.memories.c.document_id == d["id"]).limit(1)):
                checks += 1
                try:
                    memorymap.node(scope, m["id"])
                    leaks.append(f"{u['username']}: memory map opens a record from {d['filename']}")
                except HTTPException:
                    pass
            probe = (d["text"] or "")[:600]
            if len(probe.split()) < 12:
                continue
            checks += 1
            found = memorymap.view(scope, q=probe[:300])
            ids = {m["id"] for m in found["matches"]}
            if {n.get("document_id") for n in found["nodes"] if n["id"] in ids} & hidden:
                leaks.append(f"{u['username']}: memory map search on {d['filename']} text matches a hidden record")
            checks += 2
            if ev_docs(features.radar(u, probe, session_id=f"leak-{d['id']}", paused=True)) & hidden:
                leaks.append(f"{u['username']}: radar on {d['filename']} text cites a hidden document")
            if ev_docs(features.autopsy(u, "Why " + d["title"])) & hidden:
                leaks.append(f"{u['username']}: autopsy cites a hidden document")
    run.log_metrics({"layer_leaks": len(leaks), "layer_leak_checks": checks})
    return {"users": len(users), "checks": checks, "leaks": leaks, "passed": not leaks}


def run(user: str = "system") -> Dict[str, Any]:
    from .llm import enabled as llm_on
    from .embeddings import Embedder
    from .tracking import tracked

    with tracked("evaluation", "Evaluation · SAMPLE set", user,
                 params={"llm": llm_on(), "embeddings": Embedder().signature}) as r:
        with r.step("answers (hybrid)"):
            answers = eval_questions(r)
        with r.step("answers (vector-only baseline)"):
            baseline = eval_questions(r, baseline=True)
        with r.step("retrieval recall@5"):
            retrieval_ = eval_retrieval(r)
        with r.step("discovery"):
            disc = eval_discovery(r)
        with r.step("memory"):
            mem = eval_memory(r)
        with r.step("leaks") as st:
            leaks = eval_leaks(r)
            if leaks["leaks"]:
                st["status"] = "failed"
        with r.step("leaks (F1–F5)") as st:
            layer_leaks = eval_layer_leaks(r)
            if layer_leaks["leaks"]:
                st["status"] = "failed"
        result = {"run_id": r.id, "engines": {"llm": llm_on(), "embeddings": Embedder().signature},
                  "answers": answers, "baseline": {k: v for k, v in baseline.items() if k != "rows"},
                  "retrieval": retrieval_, "discovery": disc, "memory": mem, "leaks": leaks,
                  "layer_leaks": layer_leaks}
        r.set_tag("summary", json.dumps({k: answers[k] for k in ("tune", "held_out")}))
    return result


def markdown(res: Dict[str, Any]) -> str:
    a, b = res["answers"], res["baseline"]
    lines = ["# Evaluation report (SAMPLE data)", "",
             f"Engines: LLM {'on' if res['engines']['llm'] else 'off (extractive answers)'}, "
             f"embeddings `{res['engines']['embeddings']}`. Run id `{res['run_id']}`.", "",
             "## Ask Echo", "", "| Split | Questions | Evidence decision | Source recall | Citation precision | Key fact in answer |",
             "|---|---|---|---|---|---|"]
    for s in ("tune", "held_out", "all"):
        x = a[s]
        lines.append(f"| {s} | {x['questions']} | {x['evidence_decision_accuracy']:.0%} | {x['source_recall']:.0%} | "
                     f"{x['citation_precision']:.0%} | {x['key_fact_rate']:.0%} |")
    lines += ["", "Vector-only baseline (same questions):", "", "| Split | Evidence decision | Source recall | Key fact |",
              "|---|---|---|---|"]
    for s in ("tune", "held_out", "all"):
        x = b[s]
        lines.append(f"| {s} | {x['evidence_decision_accuracy']:.0%} | {x['source_recall']:.0%} | {x['key_fact_rate']:.0%} |")
    r = res["retrieval"]
    lines += ["", f"Retrieval recall@5 over {r['questions']} answerable questions: hybrid **{r['hybrid']:.0%}**, "
                  f"vector-only {r['vector_only']:.0%}.", "", "### Per question", "",
              "| Id | Split | As | Evidence ok | Source found | Key fact | Cited |", "|---|---|---|---|---|---|---|"]
    for q in a["rows"]:
        lines.append(f"| {q['id']} | {q['split']} | {q['as']} | {'yes' if q['evidence_ok'] else 'NO'} | "
                     f"{'-' if q['retrieved_ok'] is None else ('yes' if q['retrieved_ok'] else 'NO')} | "
                     f"{'-' if q['must_include_ok'] is None else ('yes' if q['must_include_ok'] else 'NO')} | "
                     f"{', '.join(sorted(set(q['cited']))) or '—'} |")
    d = res["discovery"]
    lines += ["", "## Forgotten Knowledge Discovery", "",
              f"{d['passed']} of {d['cases']} cases fully right · recall {d['recall']:.0%} · precision on labelled "
              f"look-alikes {d['precision_on_labelled']:.0%} · look-alikes rejected {d['look_alikes_rejected']:.0%} · "
              f"every applicable match cites evidence: {'yes' if d['every_match_has_evidence'] else 'no'}.", "",
              "| Case | Kind | Right | Found applicable | Expected | Must reject |", "|---|---|---|---|---|---|"]
    for c in d["rows"]:
        lines.append(f"| {c['id']} | {c['kind']} | {'yes' if c['ok'] else 'NO'} | {', '.join(c['found']) or '—'} | "
                     f"{', '.join(c['expected']) or '—'} | {', '.join(c['must_reject']) or '—'} |")
    m = res["memory"]
    lines += ["", "## Organisational memory", "",
              f"* Supersede proposals: {m['supersede']['found']}/{m['supersede']['expected']} expected found, "
              f"{m['supersede']['proposed']} proposed (precision {m['supersede']['precision']:.0%}).",
              f"* Contradiction proposals: {m['contradiction']['found']}/{m['contradiction']['expected']} expected found, "
              f"{m['contradiction']['proposed']} proposed (precision {m['contradiction']['precision']:.0%}).",
              f"* Cemetery: {m['cemetery']['correct_reason']}/{m['cemetery']['expected']} expected records with the right "
              f"reason category ({m['cemetery']['records']} records in total).", "",
              "## Leak test", "",
              f"{res['leaks']['checks']} checks across {res['leaks']['users']} users: "
              + ("**no leaks**." if res["leaks"]["passed"] else "**LEAKS FOUND**:\n\n" + "\n".join(f"* {x}" for x in res["leaks"]["leaks"])),
              "", "## Leak test — F1–F5 (shared knowledge layer)", "",
              f"{res['layer_leaks']['checks']} checks across {res['layer_leaks']['users']} users: "
              + ("**no leaks**." if res["layer_leaks"]["passed"] else "**LEAKS FOUND**:\n\n" + "\n".join(f"* {x}" for x in res["layer_leaks"]["leaks"]))]
    return "\n".join(lines) + "\n"


def fresh_database() -> None:
    """Point Echo at a new temporary SQLite database and seed the SAMPLE data (demo files too)."""
    tmp = Path(tempfile.mkdtemp(prefix="echo-eval-")) / "eval.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}"
    from .config import get_settings

    get_settings.cache_clear()
    from . import db, seed

    db.reset_engine(f"sqlite:///{tmp}")
    seed.seed(include_demo=True)


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Evaluate Echo on the SAMPLE dataset.")
    p.add_argument("--fresh", action="store_true", help="use a new temporary SQLite database and seed it")
    p.add_argument("--report", help="write a Markdown report here")
    p.add_argument("--json", help="write the full result as JSON here")
    args = p.parse_args(argv)
    if args.fresh:
        fresh_database()
    res = run()
    if args.report:
        Path(args.report).write_text(markdown(res))
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=1, default=str))
    print(markdown(res))
    return 0 if res["leaks"]["passed"] and res["layer_leaks"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
