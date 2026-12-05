"""Flow tracking: every pipeline, query and evaluation is a run (MLflow model).

A run belongs to an experiment (``ingestion``, ``retrieval``, ``evaluation``,
``maintenance``), carries params, metrics, tags and an ordered list of steps with their
status and duration. Runs are always written to Echo's own database, so the Flow Track
page works anywhere. When ``MLFLOW_TRACKING_URI`` is set, each finished run is mirrored to
that MLflow server through its REST API (experiments are created on first use).
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

import httpx

from . import db
from .config import get_settings

EXPERIMENTS = {
    "ingestion": "Document pipeline: validate, parse, translate, chunk, extract, embed, link, discover",
    "retrieval": "Ask Echo answers: rewrite, hybrid retrieval, evidence check, grounded answer",
    "discovery": "Forgotten Knowledge Discovery: candidates, judge, evidence check, notify",
    "evaluation": "Answer, citation, discovery and leak evaluation; hybrid against vector-only",
    "maintenance": "Seed, re-index and data operations",
}


class TrackedRun:
    def __init__(self, experiment: str, name: str, user: str = "system", params: Optional[Dict[str, Any]] = None,
                 tags: Optional[Dict[str, Any]] = None) -> None:
        self.id = db.new_id()
        self.experiment = experiment
        self.name = name
        self.user = user
        self.params: Dict[str, Any] = dict(params or {})
        self.tags: Dict[str, Any] = dict(tags or {})
        self.metrics: Dict[str, float] = {}
        self.steps: List[Dict[str, Any]] = []
        self.started = time.time()
        self.started_at = db.iso()
        db.insert_row(db.runs, {
            "id": self.id, "experiment": experiment, "name": name[:300], "status": "RUNNING",
            "started_at": self.started_at, "user": user, "params": self.params, "metrics": {},
            "tags": self.tags, "steps": [],
        })

    # -- logging -----------------------------------------------------------
    def log_param(self, key: str, value: Any) -> None:
        self.params[key] = value

    def log_params(self, values: Dict[str, Any]) -> None:
        self.params.update(values)

    def log_metric(self, key: str, value: float) -> None:
        self.metrics[key] = float(value)

    def log_metrics(self, values: Dict[str, float]) -> None:
        for k, v in values.items():
            self.log_metric(k, v)

    def set_tag(self, key: str, value: Any) -> None:
        self.tags[key] = value

    def add_step(self, name: str, status: str, detail: str = "", duration_ms: int = 0,
                 counts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        step = {"index": len(self.steps) + 1, "name": name, "status": status, "detail": detail,
                "duration_ms": int(duration_ms), "counts": counts or {}, "at": db.iso()}
        self.steps.append(step)
        return step

    @contextmanager
    def step(self, name: str) -> Iterator[Dict[str, Any]]:
        """Time a block; the block fills ``info['status'|'detail'|'counts']``."""
        info: Dict[str, Any] = {"status": "completed", "detail": "", "counts": {}}
        t0 = time.time()
        try:
            yield info
        except Exception as exc:
            info["status"] = "failed"
            info["detail"] = info.get("detail") or f"{type(exc).__name__}: {exc}"
            self.add_step(name, "failed", info["detail"], int((time.time() - t0) * 1000), info["counts"])
            raise
        self.add_step(name, info["status"], info["detail"], int((time.time() - t0) * 1000), info["counts"])

    def flush(self) -> None:
        db.execute(db.update(db.runs).where(db.runs.c.id == self.id).values(
            params=_jsonable(self.params), metrics=self.metrics, tags=_jsonable(self.tags), steps=self.steps))

    def finish(self, status: str = "FINISHED") -> Dict[str, Any]:
        duration = int((time.time() - self.started) * 1000)
        self.metrics.setdefault("duration_ms", float(duration))
        try:
            configured = mlflow_configured()
        except Exception:  # noqa: BLE001
            configured = False
        db.execute(db.update(db.runs).where(db.runs.c.id == self.id).values(
            status=status, ended_at=db.iso(), duration_ms=duration, params=_jsonable(self.params),
            metrics=self.metrics, tags=_jsonable(self.tags), steps=self.steps,
            mlflow_run_id="", mlflow_status="queued" if configured else "not configured"))
        if configured:  # mirrored off the request path: a slow or unreachable MLflow never delays users
            _mirror_pool().submit(_mirror_in_background, self, status, duration)
        return get_run(self.id) or {}


def _jsonable(d: Dict[str, Any]) -> Dict[str, Any]:
    out = {}
    for k, v in d.items():
        out[k] = v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
    return out


@contextmanager
def tracked(experiment: str, name: str, user: str = "system", params: Optional[Dict[str, Any]] = None,
            tags: Optional[Dict[str, Any]] = None) -> Iterator[TrackedRun]:
    run = TrackedRun(experiment, name, user, params, tags)
    try:
        yield run
    except Exception as exc:
        run.set_tag("error", f"{type(exc).__name__}: {exc}"[:300])
        run.finish("FAILED")
        raise
    run.finish("FINISHED")


def get_run(run_id: str) -> Optional[Dict[str, Any]]:
    return db.one(db.select(db.runs).where(db.runs.c.id == run_id))


def list_runs(experiment: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    stmt = db.select(db.runs).order_by(db.runs.c.started_at.desc()).limit(limit)
    if experiment:
        stmt = stmt.where(db.runs.c.experiment == experiment)
    return db.rows(stmt)


def experiment_summary() -> List[Dict[str, Any]]:
    out = []
    for name, desc in EXPERIMENTS.items():
        rs = db.rows(db.select(db.runs.c.status, db.runs.c.started_at, db.runs.c.duration_ms)
                     .where(db.runs.c.experiment == name).order_by(db.runs.c.started_at.desc()))
        finished = [r for r in rs if r["status"] == "FINISHED"]
        out.append({
            "name": name, "description": desc, "runs": len(rs),
            "failed": sum(1 for r in rs if r["status"] == "FAILED"),
            "last_run": rs[0]["started_at"] if rs else None,
            "mean_duration_ms": int(sum(r["duration_ms"] or 0 for r in finished) / len(finished)) if finished else 0,
        })
    return out


# ---- MLflow REST mirror ---------------------------------------------------

_pool: List[Any] = []
_mirror_backoff: Dict[str, float] = {"until": 0.0}
MIRROR_BACKOFF_SECONDS = 300


def _mirror_pool():
    if not _pool:
        from concurrent.futures import ThreadPoolExecutor

        _pool.append(ThreadPoolExecutor(max_workers=1, thread_name_prefix="echo-mlflow"))
    return _pool[0]


def _mirror_in_background(run: "TrackedRun", status: str, duration: int) -> None:
    mlflow_id = ""
    if time.time() < _mirror_backoff["until"]:
        mlflow_status = "skipped: MLflow failed recently; retrying after a pause"
    else:
        try:
            mlflow_id, mlflow_status = mirror_to_mlflow(run, status, duration)
        except Exception as exc:  # noqa: BLE001 — the local record is the source of truth
            _mirror_backoff["until"] = time.time() + MIRROR_BACKOFF_SECONDS
            mlflow_status = f"mirror failed: {exc}"[:200]
    try:
        db.execute(db.update(db.runs).where(db.runs.c.id == run.id).values(
            mlflow_run_id=mlflow_id, mlflow_status=mlflow_status))
    except Exception:  # noqa: BLE001
        pass


def mlflow_configured() -> bool:
    from .governance import setting

    s = get_settings()
    try:
        enabled = bool(setting("mlflow_mirror_enabled"))
    except Exception:
        enabled = True
    return bool(s.MLFLOW_TRACKING_URI) and enabled


_dbx_token: Dict[str, Any] = {"value": "", "expires": 0.0}


def databricks_token() -> str:
    """OAuth machine-to-machine token for the app's service principal (DATABRICKS_CLIENT_ID/SECRET)."""
    import os

    if _dbx_token["value"] and _dbx_token["expires"] > time.time() + 60:
        return _dbx_token["value"]
    host = os.environ.get("DATABRICKS_HOST", "").rstrip("/")
    if host and not host.startswith("http"):
        host = "https://" + host
    cid, secret = os.environ.get("DATABRICKS_CLIENT_ID", ""), os.environ.get("DATABRICKS_CLIENT_SECRET", "")
    if not (host and cid and secret):
        return os.environ.get("DATABRICKS_TOKEN", "")
    r = httpx.post(f"{host}/oidc/v1/token", auth=(cid, secret),
                   data={"grant_type": "client_credentials", "scope": "all-apis"}, timeout=8.0)
    r.raise_for_status()
    body = r.json()
    _dbx_token.update(value=body["access_token"], expires=time.time() + int(body.get("expires_in", 3600)))
    return _dbx_token["value"]


def _tracking_base() -> str:
    import os

    uri = get_settings().MLFLOW_TRACKING_URI
    if uri == "databricks":
        host = os.environ.get("DATABRICKS_HOST", "").rstrip("/")
        return host if host.startswith("http") else "https://" + host
    return uri


def _mlflow_client() -> httpx.Client:
    s = get_settings()
    headers = {"Content-Type": "application/json"}
    auth = None
    if s.MLFLOW_TRACKING_URI == "databricks":
        headers["Authorization"] = f"Bearer {databricks_token()}"
    elif s.MLFLOW_TRACKING_TOKEN:
        headers["Authorization"] = f"Bearer {s.MLFLOW_TRACKING_TOKEN}"
    elif s.MLFLOW_TRACKING_USERNAME:
        auth = (s.MLFLOW_TRACKING_USERNAME, s.MLFLOW_TRACKING_PASSWORD)
    return httpx.Client(base_url=_tracking_base() + "/api/2.0/mlflow", headers=headers, auth=auth, timeout=6.0)


_experiment_ids: Dict[str, str] = {}


def _experiment_id(client: httpx.Client, name: str) -> str:
    s = get_settings()
    full = f"{s.MLFLOW_EXPERIMENT_PREFIX}-{name}"
    if s.MLFLOW_TRACKING_URI == "databricks" and not full.startswith("/"):
        full = f"/Shared/{full}"  # Databricks experiments live in the workspace tree
    if full in _experiment_ids:
        return _experiment_ids[full]
    r = client.get("/experiments/get-by-name", params={"experiment_name": full})
    if r.status_code == 200:
        exp_id = r.json()["experiment"]["experiment_id"]
    else:
        r = client.post("/experiments/create", json={"name": full})
        r.raise_for_status()
        exp_id = r.json()["experiment_id"]
    _experiment_ids[full] = exp_id
    return exp_id


def mirror_to_mlflow(run: TrackedRun, status: str, duration_ms: int) -> tuple[str, str]:
    if not mlflow_configured():
        return "", "not configured"
    now_ms = int(time.time() * 1000)
    with _mlflow_client() as client:
        exp_id = _experiment_id(client, run.experiment)
        r = client.post("/runs/create", json={
            "experiment_id": exp_id, "run_name": run.name[:250], "start_time": int(run.started * 1000),
            "tags": [{"key": "mlflow.user", "value": run.user}, {"key": "echo.run_id", "value": run.id}],
        })
        r.raise_for_status()
        mlflow_run_id = r.json()["run"]["info"]["run_id"]
        params = [{"key": k[:250], "value": str(v)[:6000]} for k, v in run.params.items()]
        metrics = [{"key": k[:250], "value": float(v), "timestamp": now_ms, "step": 0} for k, v in run.metrics.items()]
        for st in run.steps:
            metrics.append({"key": f"step_ms.{st['name']}"[:250], "value": float(st["duration_ms"]),
                            "timestamp": now_ms, "step": st["index"]})
        tags = [{"key": k[:250], "value": str(v)[:5000]} for k, v in run.tags.items()]
        tags.append({"key": "echo.steps", "value": " → ".join(f"{s['name']}:{s['status']}" for s in run.steps)[:5000]})
        client.post("/runs/log-batch", json={"run_id": mlflow_run_id, "params": params[:100],
                                             "metrics": metrics[:1000], "tags": tags[:100]}).raise_for_status()
        client.post("/runs/update", json={"run_id": mlflow_run_id, "status": status,
                                          "end_time": now_ms}).raise_for_status()
    return mlflow_run_id, "mirrored"


def check_mlflow() -> Dict[str, Any]:
    s = get_settings()
    if not s.MLFLOW_TRACKING_URI:
        return {"state": "local", "detail": "Runs recorded in Echo's database (set MLFLOW_TRACKING_URI to mirror)."}
    try:
        with _mlflow_client() as client:
            r = client.get("/experiments/search", params={"max_results": 1})
            if r.status_code >= 400:
                r = client.post("/experiments/search", json={"max_results": 1})
            r.raise_for_status()
        return {"state": "connected", "detail": f"MLflow at {_tracking_base()} answered."}
    except Exception as exc:
        return {"state": "unreachable", "detail": f"{type(exc).__name__}: {exc}"[:200]}
