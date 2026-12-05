"""Home, Dashboard, Engines and Data pages: aggregate views."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Any, Dict, List, Optional

from . import db
from .config import VERSION, get_settings
from .embeddings import EmbeddingAdapter
from .governance import get_settings_values
from .ingest import LocalOCREngine
from .review import TRIGGER_LABELS, list_cases
from .tracking import check_mlflow, experiment_summary, list_runs


def _open_cases() -> List[Dict[str, Any]]:
    return list_cases("open")


def counts() -> Dict[str, int]:
    return {
        "documents": db.count(db.documents),
        "memories": db.count(db.memories),
        "edges": db.count(db.edges),
        "open_cases": db.count(db.proposals, db.proposals.c.state.in_(["open", "need_info"])),
        "spaces": int(db.scalar(db.select(db.func.count(db.func.distinct(db.documents.c.project_name)))) or 0),
        "courses": db.count(db.courses),
        "users": db.count(db.users),
        "runs": db.count(db.runs),
    }


def home(user: Dict[str, Any]) -> Dict[str, Any]:
    now = db.utc_now()
    today = db.iso(now.replace(hour=0, minute=0, second=0))
    cases = _open_cases()
    mems = db.rows(db.select(db.memories.c.status, db.memories.c.memory_type, db.memories.c.verified))
    attention = []
    for c in cases[:6]:
        sev = "high" if c["trigger"] in {"invalidate", "supersede"} else "medium" if c["trigger"] == "solves" else "low"
        if c["trigger"] == "invalidate":
            text = f"Constraint lifted. “{c['target_title']}” ({c['target_space']}) may be worth revisiting — {c['title']}."
        elif c["trigger"] == "supersede":
            text = f"Decision superseded. “{c['target_title']}” ({c['target_space']}) looks replaced by {c['title']}."
        elif c["trigger"] == "solves":
            text = f"Problem solved. {c['title']} may fix “{c['target_title']}”."
        else:
            text = f"Thin evidence. “{c['title']}” ({c['space']}) needs a person to verify it."
        attention.append({"kind": "case", "severity": sev, "ref": c["ref"], "id": c["id"], "text": text,
                          "state": c["state"], "created_at": c["created_at"]})
    if len(cases) > 6:
        attention.append({"kind": "more", "severity": "medium", "text": f"{len(cases) - 6} more cases are waiting in Review."})
    failed = db.rows(db.select(db.runs).where((db.runs.c.status == "FAILED") & (db.runs.c.experiment == "ingestion"))
                     .order_by(db.runs.c.started_at.desc()).limit(2))
    for r in failed:
        attention.append({"kind": "failed", "severity": "info", "text": f"Ingestion failed. {r['name']} — "
                          f"{(r.get('tags') or {}).get('error', 'see Flow Track')}", "run_id": r["id"]})
    revisit = sum(1 for m in mems if m["status"] == "REVOKED_CANDIDATE")
    if revisit:
        attention.append({"kind": "revisit", "severity": "opportunity",
                          "text": f"{revisit} rejected idea(s) now worth revisiting — their blockers were lifted."})

    by_trigger = Counter(c["trigger"] for c in cases)
    recent_docs = db.rows(db.select(db.documents.c.id, db.documents.c.title, db.documents.c.project_name,
                                    db.documents.c.source_type, db.documents.c.original_language,
                                    db.documents.c.doc_date, db.documents.c.stage, db.documents.c.created_at)
                          .order_by(db.documents.c.created_at.desc()).limit(8))
    for d in recent_docs:
        d["memories"] = db.count(db.memories, db.memories.c.document_id == d["id"])
    activity = db.rows(db.select(db.audit.c.at, db.audit.c.action, db.audit.c.object, db.audit.c.new_value)
                       .where(db.audit.c.username == user["username"]).order_by(db.audit.c.seq.desc()).limit(8))
    my_courses = []
    if user["role"] == "learner":
        from .learn import list_courses
        my_courses = list_courses(user["username"])
    return {
        "kpis": {
            "documents": db.count(db.documents),
            "documents_today": db.count(db.documents, db.documents.c.created_at >= today),
            "memories": len(mems),
            "verified_pct": int(100 * sum(1 for m in mems if m["verified"]) / len(mems)) if mems else 0,
            "revisit": revisit,
            "superseded": sum(1 for m in mems if m["status"] == "SUPERSEDED"),
            "open_cases": len(cases),
            "need_info": sum(1 for c in cases if c["state"] == "need_info"),
            "oldest_case": min((c["created_at"] for c in cases), default=None),
        },
        "attention": attention,
        "by_trigger": [{"trigger": t, "label": TRIGGER_LABELS[t], "count": by_trigger.get(t, 0)} for t in TRIGGER_LABELS],
        "recent_documents": recent_docs,
        "activity": activity,
        "courses": my_courses,
    }


def dashboard(days: Optional[int], space: Optional[str], trend: str = "month") -> Dict[str, Any]:
    now = db.utc_now()
    since = db.iso(now - timedelta(days=days)) if days else "0000"
    stmt = db.select(db.memories.c.id, db.memories.c.memory_type, db.memories.c.status, db.memories.c.project_name,
                     db.memories.c.memory_date, db.memories.c.confidence_score, db.memories.c.verified,
                     db.memories.c.phrases, db.memories.c.document_id).where(db.memories.c.memory_date >= since)
    if space:
        stmt = stmt.where(db.memories.c.project_name == space)
    mems = db.rows(stmt)
    dstmt = db.select(db.documents.c.id, db.documents.c.title, db.documents.c.project_name, db.documents.c.doc_date,
                      db.documents.c.original_language, db.documents.c.stage).where(db.documents.c.doc_date >= since)
    if space:
        dstmt = dstmt.where(db.documents.c.project_name == space)
    docs = db.rows(dstmt.order_by(db.documents.c.doc_date.desc()))

    type_counts = Counter(m["memory_type"] for m in mems)
    by_space: Dict[str, Counter] = {}
    for m in mems:
        by_space.setdefault(m["project_name"], Counter())[m["memory_type"]] += 1
    phrases = Counter(p for m in mems for p in (m.get("phrases") or []))
    langs = Counter(d["original_language"] for d in docs)

    # Trend buckets
    buckets: List[Dict[str, Any]] = []
    if trend == "year" or (days or 0) > 120 or not days:
        start = (now.replace(day=1) - timedelta(days=330)).replace(day=1)
        for i in range(12):
            y, mth = start.year + (start.month - 1 + i) // 12, (start.month - 1 + i) % 12 + 1
            key = f"{y:04d}-{mth:02d}"
            buckets.append({"key": key, "label": key})
        keyf = lambda iso_: iso_[:7]  # noqa: E731
    else:
        span = days or 90
        step = 7 if span > 31 else 1
        for i in range(span // step, -1, -1):
            d = now - timedelta(days=i * step)
            buckets.append({"key": d.strftime("%Y-%m-%d"), "label": d.strftime("%d %b")})
        keys = [b["key"] for b in buckets]

        def keyf(iso_: str) -> str:
            k = iso_[:10]
            best = keys[0]
            for kk in keys:
                if kk <= k:
                    best = kk
            return best
    idx = {b["key"]: b for b in buckets}
    for b in buckets:
        b.update({"memories": 0, "rejected": 0, "constraint_changes": 0, "documents": 0})
    for m in mems:
        b = idx.get(keyf(m["memory_date"]))
        if b:
            b["memories"] += 1
            b["rejected"] += m["memory_type"] == "REJECTED_DECISION"
            b["constraint_changes"] += m["memory_type"] == "CONSTRAINT_CHANGE"
    for d in docs:
        b = idx.get(keyf(d["doc_date"]))
        if b:
            b["documents"] += 1

    decided = db.rows(db.select(db.decisions.c.decision).where(db.decisions.c.standing == True))  # noqa: E712
    conf = sum(1 for d in decided if d["decision"] == "confirm")
    rej = sum(1 for d in decided if d["decision"] == "reject")
    return {
        "range": {"days": days, "since": since if days else None, "space": space},
        "kpis": {
            "documents": len(docs), "memories": len(mems),
            "mean_confidence": round(sum(m["confidence_score"] for m in mems) / len(mems), 3) if mems else 0,
            "revisit": sum(1 for m in mems if m["status"] == "REVOKED_CANDIDATE"),
            "superseded": sum(1 for m in mems if m["status"] == "SUPERSEDED"),
            "open_cases": db.count(db.proposals, db.proposals.c.state.in_(["open", "need_info"])),
            "engine_precision": round(conf / (conf + rej), 3) if (conf + rej) else None,
        },
        "by_type": [{"type": t, "count": type_counts.get(t, 0)} for t in
                    ["DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"]],
        "by_space": [{"space": sp, **dict(c), "total": sum(c.values())} for sp, c in
                     sorted(by_space.items(), key=lambda kv: -sum(kv[1].values()))],
        "top_phrases": [{"phrase": p, "count": n} for p, n in phrases.most_common(12)],
        "languages": [{"language": k, "count": v} for k, v in langs.most_common()],
        "trend": buckets,
        "recent_documents": docs[:10],
        "spaces": sorted({d["project_name"] for d in db.rows(db.select(db.documents.c.project_name))}),
    }


def engines() -> Dict[str, Any]:
    s = get_settings()
    vals = get_settings_values()
    emb = EmbeddingAdapter()
    last_ing = list_runs("ingestion", 1)
    last_ret = list_runs("retrieval", 1)
    from .hipporag import build_graph
    g = build_graph(vals["synonym_threshold"])
    mm = check_mlflow()

    def last(r):
        return f"{r[0]['started_at'][11:16]} · {r[0]['name'][:40]}" if r else "—"

    llm_state = "ready" if (s.llm_configured and vals["llm_enabled"]) else ("off" if s.llm_configured else "fallback")
    return {"engines": [
        {"id": "extractor", "name": "Extractor (LLM)", "state": llm_state,
         "rows": {"Model": s.GEMMA_MODEL_NAME if s.llm_configured else "Cue-based extractor (no LLM)",
                  "Provider": s.GEMMA_PROVIDER if s.llm_configured else "in-process",
                  "Host": (s.GEMMA_API_URL.split("/")[2] if "//" in s.GEMMA_API_URL else s.GEMMA_API_URL) or "In-process · CPU",
                  "Connection": "configured" if s.llm_configured else "not configured",
                  "Last run": last(last_ing)},
         "foot": "Set GEMMA_API_URL / GEMMA_API_KEY for Gemma extraction, evolution and answers."},
        {"id": "embeddings", "name": "Semantic encoder", "state": "ready" if s.embeddings_configured else "fallback",
         "rows": {"Model": s.EMBEDDING_MODEL_NAME if s.embeddings_configured else "Hashing encoder (lexical)",
                  "Signature": emb.signature, "Dimensions": str(s.EMBEDDING_DIM),
                  "Connection": "configured" if s.embeddings_configured else "not configured",
                  "Vectors": f"{db.count(db.memories, db.memories.c.embed_signature == emb.signature)} of {db.count(db.memories)} memories"},
         "foot": "Vectors from different encoders never mix; re-index from Data after switching."},
        {"id": "hipporag", "name": "HippoRAG graph retrieval", "state": "ready",
         "rows": {"Model": "Personalized PageRank over phrase + passage graph",
                  "Graph": f"{g.stats()['phrase_nodes']} phrases · {g.stats()['passage_nodes']} passages",
                  "Edges": f"{g.stats()['mention_edges']} mention · {g.stats()['synonym_edges']} synonym · {g.stats()['evolution_edges']} evolution",
                  "Params": f"damping {vals['ppr_damping']} · passage w {vals['passage_node_weight']} · link k {vals['linking_top_k']}",
                  "Last run": last(last_ret)},
         "foot": "Ranks memories by PPR mass from the query's linked phrases (OSU-NLP HippoRAG 2)."},
        {"id": "translator", "name": "Indic translator",
         "state": "ready" if (s.translator_configured and vals["translator_enabled"]) else "fallback",
         "rows": {"Model": s.TRANSLATOR_PROVIDER if s.translator_configured else "Glossary + script detection",
                  "Languages": "Hindi · Tamil · Telugu · Kannada · Malayalam · Bengali · Gujarati · code-switched",
                  "Host": (s.TRANSLATOR_API_URL.split("/")[2] if "//" in s.TRANSLATOR_API_URL else "In-process"),
                  "Connection": "configured" if s.translator_configured else "not configured",
                  "Last run": last(last_ing)},
         "foot": "Originals are kept as the record; translation is for reading and extraction."},
        {"id": "ocr", "name": "OCR engine", "state": "ready" if LocalOCREngine.available() else "unavailable",
         "rows": {"Model": "RapidOCR (ONNX)", "Version": "rapidocr-onnxruntime",
                  "Host": "In-process · CPU", "Connection": "Loaded" if LocalOCREngine.available() else "Not installed on this host",
                  "Inputs": "PNG · JPG · scanned PDF"},
         "foot": "Digital PDFs, PPTX, TXT, MD and CSV never need OCR."},
        {"id": "tracking", "name": "Experiment tracking", "state": {"connected": "ready", "local": "ready", "unreachable": "warning"}[mm["state"]],
         "rows": {"Model": "MLflow" + (" · mirrored" if mm["state"] == "connected" else " model · local store"),
                  "Host": s.MLFLOW_TRACKING_URI or "TRIVORA database",
                  "Experiments": ", ".join(f"{e['name']} ({e['runs']})" for e in experiment_summary()),
                  "Connection": mm["detail"][:80],
                  "Last run": last(list_runs(None, 1))},
         "foot": "Every ingest, query and evaluation is a run with params, metrics and timed steps."},
    ]}


def data_overview() -> Dict[str, Any]:
    s = get_settings()
    emb = EmbeddingAdapter()
    return {
        "database": db.backend_label(), "ephemeral": s.is_ephemeral_store, "counts": counts(),
        "embedding_signature": emb.signature,
        "stale_vectors": db.count(db.memories, (db.memories.c.embed_signature != emb.signature) |
                                  db.memories.c.embedding.is_(None)),
        "version": VERSION,
    }
