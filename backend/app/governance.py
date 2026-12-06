"""Audit trail (hash-chained, append-only), system log and tunable settings."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from . import db

GENESIS = "0" * 64

# Every threshold the engines use, editable by an administrator in Settings.
DEFAULT_SETTINGS: Dict[str, Any] = {
    # Retrieval (hybrid: BM25 + vector + HippoRAG-style graph, fused with RRF)
    "top_k": 6,
    "ppr_damping": 0.5,
    "passage_node_weight": 0.05,
    "linking_top_k": 5,
    "evidence_min_coverage": 0.34,
    # Organisational memory
    "supersede_similarity": 0.30,
    "verify_below_confidence": 0.75,
    "rule_min_confidence": 0.70,
    # Forgotten Knowledge Discovery
    "discovery_min_score": 0.25,
    "discovery_candidates": 8,
    # Engines
    "llm_enabled": True,
    "translator_enabled": True,
    "mlflow_mirror_enabled": True,
}

SETTING_HELP: Dict[str, str] = {
    "top_k": "Ask Echo · passages given to the answer",
    "ppr_damping": "Graph · Personalized PageRank damping",
    "passage_node_weight": "Graph · weight of vector scores in the PPR reset vector",
    "linking_top_k": "Graph · phrase nodes linked from a question",
    "evidence_min_coverage": "Ask Echo · share of question terms the best passage must contain, else 'not enough evidence'",
    "supersede_similarity": "Memory · similarity for proposing that a newer decision replaces an older one",
    "verify_below_confidence": "Memory · extracted units below this confidence wait for a person to verify",
    "rule_min_confidence": "Rules · R1: extracted units below this confidence are not stored",
    "discovery_min_score": "Discovery · minimum retrieval score for a candidate to be judged",
    "discovery_candidates": "Discovery · candidates judged per new item",
    "llm_enabled": "Use Gemma for extraction, judging and answers when configured",
    "translator_enabled": "Use the live Indic translator when configured",
    "mlflow_mirror_enabled": "Mirror runs to an MLflow tracking server when configured",
}


# A request reads settings many times (each pipeline step and engine asks). They are cached per process
# for a few seconds, per database, so a change made in another serverless instance shows up within
# SETTINGS_TTL_S; a change made here is visible at once.
SETTINGS_TTL_S = 15.0
_settings_cache: Dict[str, Any] = {}


def _stored_settings() -> Dict[str, Any]:
    import time

    key, now = id(db.get_engine()), time.monotonic()
    hit = _settings_cache.get("v")
    if hit and hit[0] == key and now - hit[1] < SETTINGS_TTL_S:
        return hit[2]
    stored = {r["key"]: r["value"] for r in db.rows(db.select(db.app_settings))}
    _settings_cache["v"] = (key, now, stored)
    return stored


def get_settings_values() -> Dict[str, Any]:
    stored = _stored_settings()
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
        _settings_cache.clear()
        audit_event(who["username"], who["role"], "Setting changed", key, str(current[key]), str(value))
    _settings_cache.clear()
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
