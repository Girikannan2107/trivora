"""Vercel entry point for every /api/* request: the whole Echo API runs inside this function.

The web app (frontend/dist) is served by Vercel's CDN; vercel.json routes only /api/* here.
Data lives in Postgres (DATABASE_URL), because each function's own disk is temporary.
"""

from __future__ import annotations

import os
import sys


def _startup_failed_app(exc: BaseException):
    """Without this, Vercel only shows FUNCTION_INVOCATION_FAILED. Name the error type and, for a
    settings error, the variable names (never their values); the full traceback goes to the logs."""
    import traceback

    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    traceback.print_exc()
    fields = ""
    if hasattr(exc, "errors"):
        try:
            fields = ", ".join(sorted({str(e["loc"][0]) for e in exc.errors() if e.get("loc")}))
        except Exception:  # noqa: BLE001
            fields = ""
    detail = (f"Echo could not start: {type(exc).__name__}"
              + (f" in the environment variable(s) {fields}" if fields else "")
              + ". The full error is in the Vercel runtime logs.")

    async def failed(request):
        return JSONResponse({"detail": detail}, status_code=503)

    return Starlette(routes=[Route("/{path:path}", failed, methods=["GET", "POST", "PUT", "PATCH", "DELETE"])])


def _build_app():
    backend = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    try:
        from app.main import app as _local_app  # noqa: E402
    except Exception as exc:  # noqa: BLE001
        return _startup_failed_app(exc)
    return _local_app


app = _build_app()
