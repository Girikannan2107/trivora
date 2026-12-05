"""Vercel entry point for every /api/* request.

Two modes, chosen by environment variables in the Vercel project:

* **Proxy mode** (``ECHO_BACKEND_URL`` is set): the Echo API runs as a Databricks App and this
  function forwards each request to it. A Databricks App only accepts callers with a Databricks
  token, so the function signs in as a service principal (OAuth machine-to-machine:
  ``DATABRICKS_HOST``, ``DATABRICKS_CLIENT_ID``, ``DATABRICKS_CLIENT_SECRET``) and sends that token in
  ``Authorization``. The user's own Echo session travels separately: the browser keeps it in an
  HttpOnly ``echo_session`` cookie on the Vercel domain, and this function copies it into the
  ``X-Echo-Session`` header. The browser never sees a Databricks credential.
* **All-in-one mode** (no ``ECHO_BACKEND_URL``): the FastAPI app itself runs inside this function.
  Good for a quick demo; use ``DATABASE_URL`` (Postgres) so data survives cold starts.
"""

from __future__ import annotations

import os
import sys
import time
import threading

BACKEND_URL = os.environ.get("ECHO_BACKEND_URL", "").strip().rstrip("/")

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
    if not BACKEND_URL:
        BACKEND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
        if BACKEND not in sys.path:
            sys.path.insert(0, BACKEND)
        try:
            from app.main import app as _local_app  # noqa: E402
        except Exception as exc:  # noqa: BLE001
            return _startup_failed_app(exc)
        return _local_app

    import httpx
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response
    from starlette.routing import Route

    COOKIE = "echo_session"
    HOP = {"host", "connection", "keep-alive", "transfer-encoding", "te", "upgrade", "proxy-authorization",
           "authorization", "cookie", "content-length", "x-echo-session", "accept-encoding"}
    _token = {"value": "", "expires": 0.0}
    _lock = threading.Lock()
    _client = httpx.Client(timeout=httpx.Timeout(90.0, connect=10.0), follow_redirects=False)

    class ProxyConfigError(Exception):
        """A Vercel setting for the Databricks sign-in is missing or wrong. Messages name settings, never values."""

    def _env(name: str) -> str:
        v = os.environ.get(name, "").strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1].strip()
        return v

    def databricks_token() -> str:
        """Service-principal OAuth token, cached until a minute before it expires."""
        with _lock:
            if _token["value"] and _token["expires"] - 60 > time.time():
                return _token["value"]
            static = _env("DATABRICKS_TOKEN")
            cid, secret = _env("DATABRICKS_CLIENT_ID"), _env("DATABRICKS_CLIENT_SECRET")
            host = _env("DATABRICKS_HOST").rstrip("/")
            if not (cid and secret and host):
                if static:
                    return static
                missing = [n for n, v in (("DATABRICKS_HOST", host), ("DATABRICKS_CLIENT_ID", cid),
                                          ("DATABRICKS_CLIENT_SECRET", secret)) if not v]
                raise ProxyConfigError("Missing in the Vercel environment variables: " + ", ".join(missing) + ".")
            if not host.startswith("http"):
                host = "https://" + host
            if "databricksapps.com" in host:
                raise ProxyConfigError("DATABRICKS_HOST is set to the app's URL. Set it to the workspace URL "
                                       "(the address you sign in to Databricks with, https://dbc-….cloud.databricks.com); "
                                       "the app's URL goes in ECHO_BACKEND_URL.")
            try:
                r = _client.post(f"{host}/oidc/v1/token", auth=(cid, secret),
                                 data={"grant_type": "client_credentials", "scope": "all-apis"})
            except httpx.HTTPError as exc:
                raise ProxyConfigError(f"Could not reach DATABRICKS_HOST ({type(exc).__name__}). "
                                       "Check that it is the workspace URL.") from exc
            if r.status_code in (400, 401, 403):
                raise ProxyConfigError("Databricks rejected DATABRICKS_CLIENT_ID or DATABRICKS_CLIENT_SECRET. "
                                       "Use the service principal's application (client) ID and an OAuth secret "
                                       "created for it (not a personal access token).")
            if r.status_code != 200:
                raise ProxyConfigError(f"DATABRICKS_HOST answered {r.status_code} to the sign-in request. "
                                       "It must be the workspace URL, https://dbc-….cloud.databricks.com.")
            try:
                body = r.json()
                _token["value"] = body["access_token"]
            except (ValueError, KeyError) as exc:
                raise ProxyConfigError("DATABRICKS_HOST did not return a token. It must be the workspace URL.") from exc
            _token["expires"] = time.time() + int(body.get("expires_in", 3600))
            return _token["value"]

    def _secure() -> bool:
        return os.environ.get("VERCEL_ENV", "") != "" or os.environ.get("COOKIE_SECURE", "") == "true"

    def _session_cookie(resp: Response, token: str, max_age: int) -> None:
        resp.set_cookie(COOKIE, token, max_age=max_age, httponly=True, secure=_secure(), samesite="lax", path="/")

    async def proxy(request: Request) -> Response:
        path = request.url.path
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP}
        session = request.cookies.get(COOKIE)
        if session:
            headers["X-Echo-Session"] = session
        try:
            token = databricks_token()
        except ProxyConfigError as exc:
            print(f"Echo proxy: {exc}", file=sys.stderr)  # shown in the Vercel runtime logs
            return JSONResponse({"detail": f"The proxy could not sign in to Databricks: {exc}"}, 502)
        except httpx.HTTPError:
            return JSONResponse({"detail": "The proxy could not sign in to Databricks. Check DATABRICKS_* settings."}, 502)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body = await request.body()
        try:
            r = _client.request(request.method, BACKEND_URL + path, params=request.url.query or None,
                                headers=headers, content=body)
        except httpx.HTTPError:
            return JSONResponse({"detail": "The Echo backend did not answer. Is the Databricks App running?"}, 502)
        if r.status_code in (301, 302, 303, 307, 308) and "login" in r.headers.get("location", ""):
            return JSONResponse({"detail": "Databricks refused the proxy's token. Give the service principal CAN USE on the app."}, 502)
        out_headers = {k: v for k, v in r.headers.items()
                       if k.lower() not in {"content-length", "content-encoding", "transfer-encoding", "connection", "set-cookie"}}
        resp = Response(r.content, status_code=r.status_code, headers=out_headers)
        # The session cookie belongs to the Vercel domain: set it here from the login reply.
        if path == "/api/auth/login" and r.status_code == 200:
            try:
                tok = r.json().get("token")
                hours = int(r.json().get("expires_in_hours", 12))
            except ValueError:
                tok, hours = None, 12
            if tok:
                _session_cookie(resp, tok, hours * 3600)
        elif path == "/api/auth/logout":
            resp.delete_cookie(COOKIE, path="/")
        return resp

    return Starlette(routes=[Route("/{path:path}", proxy, methods=["GET", "POST", "PUT", "PATCH", "DELETE"])])


app = _build_app()
