"""Audit trail (hash-chained, append-only), system log and tunable settings."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from . import db

GENESIS = "0" * 64

# Every threshold the engines use, editable by an administrator in Settings.
DEFAULT_SETTINGS: Dict[str, Any] = {
    # Ruleset (R1–R4)
    "min_confidence": 0.70,
    "min_summary_chars": 12,
    "min_rationale_chars": 20,
    "duplicate_jaccard": 0.88,
    # Thin evidence: accepted memories below this confidence go to review for verification
    "verify_below_confidence": 0.85,
    # Mental model: candidate pairs for evolution proposals
    "evolution_similarity": 0.55,
    "evolution_keyword_overlap": 0.40,
    # HippoRAG retrieval
    "ppr_damping": 0.5,
    "passage_node_weight": 0.05,
    "linking_top_k": 5,
    "synonym_threshold": 0.80,
    # Déjà vu
    "deja_vu_threshold": 0.30,
    # Engines
    "llm_enabled": True,
    "translator_enabled": True,
    "mlflow_mirror_enabled": True,
}

SETTING_HELP: Dict[str, str] = {
    "min_confidence": "R1 · units below this extraction confidence are rejected",
    "min_summary_chars": "R3 · minimum summary length",
    "min_rationale_chars": "R3 · minimum rationale / constraint length",
    "duplicate_jaccard": "R4 · token Jaccard at which a unit is a duplicate",
    "verify_below_confidence": "Accepted memories below this confidence wait for a person to verify",
    "evolution_similarity": "Mental model · vector similarity for an evolution candidate",
    "evolution_keyword_overlap": "Mental model · keyword overlap for an evolution candidate",
    "ppr_damping": "HippoRAG · Personalized PageRank damping",
    "passage_node_weight": "HippoRAG · weight of dense passage scores in the PPR reset vector",
    "linking_top_k": "HippoRAG · phrase nodes linked from a query",
    "synonym_threshold": "HippoRAG · similarity for a synonym edge between phrases",
    "deja_vu_threshold": "Déjà vu · minimum score for an alert",
    "llm_enabled": "Use Gemma for extraction, evolution and answers when configured",
    "translator_enabled": "Use the live Indic translator when configured",
    "mlflow_mirror_enabled": "Mirror runs to the MLflow tracking server when configured",
}


def get_settings_values() -> Dict[str, Any]:
    stored = {r["key"]: r["value"] for r in db.rows(db.select(db.app_settings))}
    values = dict(DEFAULT_SETTINGS)
    for k, v in stored.items():
        if k in values:
            values[k] = v
    return values


def setting(key: str) -> Any:
    return get_settings_values()[key]


def update_settings(changes: Dict[str, Any], who: Dict[str, Any]) -> Dict[str, Any]:
    current = get_settings_values()
    for key, value in changes.items():
        if key not in DEFAULT_SETTINGS:
            raise ValueError(f"Unknown setting '{key}'")
        default = DEFAULT_SETTINGS[key]
        if isinstance(default, bool):
            value = bool(value)
        elif isinstance(default, int) and not isinstance(default, bool):
            value = int(value)
        elif isinstance(default, float):
            value = float(value)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"'{key}' must be between 0 and 1")
        if key == "ppr_damping" and not 0 < value < 1:
            raise ValueError("ppr_damping must be strictly between 0 and 1")
        if current[key] == value:
            continue
        existing = db.one(db.select(db.app_settings).where(db.app_settings.c.key == key))
        if existing:
            db.execute(db.update(db.app_settings).where(db.app_settings.c.key == key).values(value=value))
        else:
            db.insert_row(db.app_settings, {"key": key, "value": value})
        audit_event(who["username"], who["role"], "Setting changed", key, str(current[key]), str(value))
    return get_settings_values()


# ---- audit ----------------------------------------------------------------

def _entry_hash(entry: Dict[str, Any]) -> str:
    body = {k: entry[k] for k in ("seq", "at", "username", "role", "action", "object",
                                  "prev_value", "new_value", "result", "prev_hash")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def audit_event(username: str, role: str, action: str, object_: str = "", prev_value: str = "",
                new_value: str = "", result: str = "Success") -> Dict[str, Any]:
    last = db.one(db.select(db.audit).order_by(db.audit.c.seq.desc()).limit(1))
    entry = {
        "seq": (last["seq"] + 1) if last else 1,
        "at": db.iso(),
        "username": username,
        "role": role,
        "action": action,
        "object": (object_ or "")[:300],
        "prev_value": (prev_value or "")[:2000],
        "new_value": (new_value or "")[:2000],
        "result": result,
        "prev_hash": last["hash"] if last else GENESIS,
    }
    entry["hash"] = _entry_hash(entry)
    db.insert_row(db.audit, entry)
    return entry


def verify_chain() -> Dict[str, Any]:
    entries = db.rows(db.select(db.audit).order_by(db.audit.c.seq))
    prev = GENESIS
    for e in entries:
        if e["prev_hash"] != prev or _entry_hash(e) != e["hash"]:
            return {"intact": False, "entries": len(entries), "broken_at": e["seq"],
                    "message": f"Chain broken at entry #{e['seq']} — it was changed after it was written."}
        prev = e["hash"]
    first = entries[0]["at"] if entries else None
    return {"intact": True, "entries": len(entries), "broken_at": None, "since": first,
            "message": f"Chain intact. {len(entries)} entries" + (f" since {first[:10]}" if first else "") + "."}


# ---- system log -----------------------------------------------------------

def log(level: str, source: str, message: str) -> None:
    try:
        db.insert_row(db.syslog, {"at": db.iso(), "level": level, "source": source, "message": message[:2000]})
    except Exception:
        pass


def recent_syslog(limit: int = 300, level: Optional[str] = None) -> List[Dict[str, Any]]:
    stmt = db.select(db.syslog).order_by(db.syslog.c.id.desc()).limit(limit)
    if level:
        stmt = stmt.where(db.syslog.c.level == level)
    return db.rows(stmt)
