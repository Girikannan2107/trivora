"""Accounts, sessions and role checks.

One sign-in; the account's role decides what opens:

* ``manager`` – programme manager: everything in the workspace, confirms Cemetery records,
  approves lessons, resolves contradictions; reads every record.
* ``mentor``  – reads programme records plus the shared records of the startups they mentor;
  reviews changes and contradictions for those startups.
* ``founder`` – reads programme records plus their own startup's shared records.
* ``admin``   – runs the platform (engines, flow tracking, settings, logs, users, data) and records
  no knowledge decisions.

A session token travels in an HttpOnly ``echo_session`` cookie (same-origin deployments) or in the
``X-Echo-Session`` header (the Vercel proxy in front of a Databricks App, where the
``Authorization`` header carries the Databricks token).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from datetime import timedelta
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, Request

from . import db
from .config import get_settings

MAX_FAILED = 5
LOCK_MINUTES = 5
PBKDF2_ROUNDS = 120_000


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, rounds, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        return False


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


SESSION_COOKIE = "echo_session"
SESSION_HEADER = "x-echo-session"


def make_token(user: Dict[str, Any]) -> str:
    s = get_settings()
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user["username"],
        "role": user["role"],
        "exp": int(time.time()) + s.TOKEN_HOURS * 3600,
    }
    signing_input = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(payload).encode())}"
    sig = hmac.new(s.session_secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64(sig)}"


def read_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        h, p, sig = token.split(".")
        expected = hmac.new(get_settings().session_secret.encode(), f"{h}.{p}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64(expected), sig):
            return None
        payload = json.loads(_unb64(p))
        if payload.get("exp", 0) < time.time():
            return None
        return payload
    except Exception:
        return None


def public_user(u: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": u["id"],
        "username": u["username"],
        "full_name": u["full_name"],
        "email": u.get("email") or "",
        "role": u["role"],
        "role_label": ROLE_LABELS.get(u["role"], u["role"]),
        "startups": u.get("startups") or [],
        "title": u.get("title") or "",
        "active": bool(u.get("active", True)),
        "created_at": u.get("created_at"),
        "last_login": u.get("last_login"),
        "locked_until": u.get("locked_until"),
        "prefs": u.get("prefs") or {},
    }


ROLE_LABELS = {"admin": "Platform Administrator", "manager": "Programme Manager", "mentor": "Mentor",
               "founder": "Founder"}
ROLES = tuple(ROLE_LABELS)


def authenticate(username: str, password: str) -> Dict[str, Any]:
    """Check a sign-in; lock the account for five minutes after five failures. Every attempt is recorded."""
    from .governance import audit_event, log

    uname = username.strip().lower()
    u = db.one(db.select(db.users).where(db.func.lower(db.users.c.username) == uname))
    now = db.utc_now()

    def record(success: bool, detail: str) -> None:
        db.insert_row(db.signins, {"username": uname, "at": db.iso(now), "success": success, "detail": detail})

    if not u:
        record(False, "unknown account")
        raise HTTPException(401, "Username or password is not right.")
    if not u.get("active", True):
        record(False, "account disabled")
        raise HTTPException(403, "This account is disabled. Ask an administrator.")
    if u.get("locked_until") and db.parse_iso(u["locked_until"]) > now:
        record(False, "locked")
        mins = max(1, int((db.parse_iso(u["locked_until"]) - now).total_seconds() // 60) + 1)
        raise HTTPException(423, f"Locked after {MAX_FAILED} failed attempts. Try again in {mins} minute(s).")
    if not verify_password(password, u["password_hash"]):
        failed = (u.get("failed_attempts") or 0) + 1
        values: Dict[str, Any] = {"failed_attempts": failed}
        if failed >= MAX_FAILED:
            values = {"failed_attempts": 0, "locked_until": db.iso(now + timedelta(minutes=LOCK_MINUTES))}
            log("WARN", "auth", f"Account {uname} locked after {MAX_FAILED} failed sign-ins")
        db.execute(db.update(db.users).where(db.users.c.id == u["id"]).values(**values))
        record(False, "wrong password")
        left = MAX_FAILED - failed if failed < MAX_FAILED else 0
        raise HTTPException(401, "Username or password is not right." + (f" {left} attempt(s) left." if left else ""))

    db.execute(db.update(db.users).where(db.users.c.id == u["id"]).values(
        failed_attempts=0, locked_until=None, last_login=db.iso(now)))
    record(True, "signed in")
    audit_event(u["username"], u["role"], "Signed in")
    return u


def _candidate_tokens(request: Request) -> list:
    out = []
    if request.headers.get(SESSION_HEADER):
        out.append(request.headers[SESSION_HEADER].strip())
    if request.cookies.get(SESSION_COOKIE):
        out.append(request.cookies[SESSION_COOKIE])
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        out.append(auth[7:].strip())  # local tools; on Databricks this is the platform token and fails to verify
    return out


def current_user(request: Request) -> Dict[str, Any]:
    payload = None
    for token in _candidate_tokens(request):
        payload = read_token(token)
        if payload:
            break
    if not payload:
        raise HTTPException(401, "Sign in first.")
    u = db.one(db.select(db.users).where(db.users.c.username == payload["sub"]))
    if not u or not u.get("active", True):
        raise HTTPException(401, "This account is no longer active.")
    return u


def require(*roles: str):
    def dep(user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
        if user["role"] not in roles:
            raise HTTPException(403, "Your role does not open this page.")
        return user

    return dep
