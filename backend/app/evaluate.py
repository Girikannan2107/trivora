"""Evaluation run: the engine against reviewers, and HippoRAG against plain dense retrieval."""

from __future__ import annotations

from typing import Any, Dict

import numpy as np

from . import db
from .embeddings import EmbeddingAdapter, EmbeddingUnavailable
from .governance import audit_event, get_settings_values
from .hipporag import build_graph, retrieve
from .tracking import tracked


def run_evaluation(user: Dict[str, Any]) -> Dict[str, Any]:
    s = get_settings_values()
    with tracked("evaluation", "Engine vs reviewers · HippoRAG vs dense", user["username"],
                 {"damping": s["ppr_damping"], "passage_node_weight": s["passage_node_weight"],
                  "linking_top_k": s["linking_top_k"]}) as run:
        with run.step("Reviewer agreement") as st:
            props = {p["id"]: p for p in db.rows(db.select(db.proposals))}
            standing = db.rows(db.select(db.decisions).where(db.decisions.c.standing == True))  # noqa: E712
            by_trigger: Dict[str, Dict[str, int]] = {}
            for d in standing:
                p = props.get(d["proposal_id"])
                if not p or d["decision"] == "need_info":
                    continue
                t = by_trigger.setdefault(p["trigger"], {"confirmed": 0, "rejected": 0})
                t["confirmed" if d["decision"] == "confirm" else "rejected"] += 1
            conf = sum(t["confirmed"] for t in by_trigger.values())
            rej = sum(t["rejected"] for t in by_trigger.values())
            precision = conf / (conf + rej) if conf + rej else 0.0
            st["detail"] = f"{conf} confirmed · {rej} rejected · precision {precision:.2f}"
            st["counts"] = {"decided": conf + rej}
            run.log_metric("engine_precision", precision)
            for trig, t in by_trigger.items():
                n = t["confirmed"] + t["rejected"]
                run.log_metric(f"precision.{trig}", t["confirmed"] / n if n else 0.0)

        with run.step("Retrieval self-test") as st:
            # Each memory is queried by its rationale; does retrieval bring back that memory?
            mems = db.rows(db.select(db.memories.c.id, db.memories.c.rationale_or_constraint, db.memories.c.embedding,
                                     db.memories.c.embed_signature))
            emb = EmbeddingAdapter()
            g = build_graph(s["synonym_threshold"])
            hits_h, hits_d, rr_h, rr_d = 0, 0, 0.0, 0.0
            n = 0
            for m in mems:
                q = m["rationale_or_constraint"]
                res = retrieve(q, top_k=5, damping=s["ppr_damping"], passage_node_weight=s["passage_node_weight"],
                               linking_top_k=int(s["linking_top_k"]), synonym_threshold=s["synonym_threshold"])
                ids = [mid for mid, _ in res.ranked]
                if m["id"] in ids:
                    hits_h += 1
                    rr_h += 1 / (ids.index(m["id"]) + 1)
                if g.memory_vectors is not None:
                    try:
                        qv = np.array(emb.embed_text(q))
                    except EmbeddingUnavailable:
                        qv = None
                    if qv is not None:
                        order = list(np.argsort(-(g.memory_vectors @ (qv / (np.linalg.norm(qv) + 1e-12))))[:5])
                        dense_ids = [g.memory_ids[i] for i in order]
                        if m["id"] in dense_ids:
                            hits_d += 1
                            rr_d += 1 / (dense_ids.index(m["id"]) + 1)
                n += 1
            recall_h = hits_h / n if n else 0.0
            recall_d = hits_d / n if n else 0.0
            run.log_metrics({"hipporag_recall_at_5": recall_h, "dense_recall_at_5": recall_d,
                             "hipporag_mrr": rr_h / n if n else 0.0, "dense_mrr": rr_d / n if n else 0.0,
                             "queries": n})
            st["detail"] = f"{n} queries · recall@5 HippoRAG {recall_h:.2f} vs dense {recall_d:.2f}"
            st["counts"] = {"queries": n}
    audit_event(user["username"], user["role"], "Evaluation run", run.id[:8], "",
                f"precision {precision:.2f} · recall@5 {recall_h:.2f}")
    from .tracking import get_run
    return get_run(run.id) or {}
