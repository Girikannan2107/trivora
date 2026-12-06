"""Regression snapshot of the existing features (E1 discovery, E2 Ask Echo, E3 conflicts, memory links).

The snapshot was frozen before F1–F5 were added. New features must not change any of these outputs:

    python -m app.regression --write   # (re)freeze — only when an existing feature is changed on purpose
    python -m app.regression --check   # compare a fresh SAMPLE evaluation with the frozen snapshot

The check runs ``evaluate.run`` on a fresh SAMPLE database (``evaluate --fresh`` semantics).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = ROOT / "eval" / "regression_snapshot.json"


def capture(result: Dict[str, Any]) -> Dict[str, Any]:
    """The parts of an evaluation result that existing features produce."""
    return {
        "answers": {r["id"]: {"answer": r["answer"], "cited": r["cited"], "enough_evidence": r["enough_evidence"],
                              "engine": r["engine"]} for r in result["answers"]["rows"]},
        "discovery": {r["id"]: {"ok": r["ok"], "found": r["found"]} for r in result["discovery"]["rows"]},
        "memory": result["memory"],
        "retrieval": {"hybrid": result["retrieval"]["hybrid"], "vector_only": result["retrieval"]["vector_only"]},
        "leaks": result["leaks"]["leaks"],
    }


def diff(old: Dict[str, Any], new: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for section in ("answers", "discovery"):
        for key, val in old[section].items():
            got = new[section].get(key)
            if got != val:
                out.append(f"{section}.{key}: expected {json.dumps(val)[:300]} got {json.dumps(got)[:300]}")
    for section in ("memory", "retrieval", "leaks"):
        if old[section] != new[section]:
            out.append(f"{section}: expected {old[section]} got {new[section]}")
    return out


def fresh_result() -> Dict[str, Any]:
    from . import evaluate

    evaluate.fresh_database()
    return evaluate.run("regression")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    snap = capture(fresh_result())
    if a.write:
        SNAPSHOT.write_text(json.dumps(snap, indent=1, ensure_ascii=False) + "\n")
        print(f"Wrote {SNAPSHOT}")
        return 0
    problems = diff(json.loads(SNAPSHOT.read_text()), snap)
    print("\n".join(problems) if problems else "Regression check passed: existing outputs unchanged.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
