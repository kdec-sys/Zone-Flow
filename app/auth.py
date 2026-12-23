"""Local single-user workspace: persistent local admin, CSRF and access helpers.

This build has no sign-in, accounts, sessions, OTP or payments. Every request
belongs to one persistent local admin profile stored in the SQLite database.
"""
from __future__ import annotations

import secrets

from fastapi import HTTPException, Request

from . import db
from .config import CSRF_COOKIE

LOCAL_PROVIDER = "local"
LOCAL_NAME = "Local Trader"


def local_user() -> dict:
    """Return the persistent local admin row, creating it if needed."""
    row = db.q1("SELECT * FROM users WHERE provider=? ORDER BY id LIMIT 1", (LOCAL_PROVIDER,))
    if row is None:
        now = db.utcnow()
        db.ex(
            "INSERT INTO users(name, email, avatar, whatsapp, provider, role, created_at, last_login_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (LOCAL_NAME, None, "", None, LOCAL_PROVIDER, "admin", db.iso(now), db.iso(now)),
        )
        row = db.q1("SELECT * FROM users WHERE provider=? ORDER BY id LIMIT 1", (LOCAL_PROVIDER,))
    return row


def _decorate(row: dict) -> dict:
    user = dict(row)
    ent = {
        "access": True,
        "kind": "admin",
        "label": "Local admin access",
        "expires_at": None,
        "days_left": None,
    }
    user["entitlement"] = ent
    user["access"] = True
    display = (user.get("name") or "").strip() or LOCAL_NAME
    user["display"] = display
    user["initials"] = "".join(p[0].upper() for p in display.split()[:2]) or "T"
    return user


# ---------------------------------------------------------------------------
# FastAPI dependencies (always satisfied by the local admin)
# ---------------------------------------------------------------------------

def current_user(request: Request) -> dict:
    cached = getattr(request.state, "user", None)
    if cached:
        return cached
    user = _decorate(local_user())
    request.state.user = user
    return user


def require_user(request: Request) -> dict:
    return current_user(request)


def require_access(request: Request) -> dict:
    return current_user(request)


def require_admin(request: Request) -> dict:
    return current_user(request)


# ---------------------------------------------------------------------------
# CSRF (double-submit cookie; weather/theme cookies are kept separate)
# ---------------------------------------------------------------------------

def ensure_csrf(request: Request) -> str:
    token = request.cookies.get(CSRF_COOKIE)
    if not token:
        token = secrets.token_urlsafe(24)
    return token


def verify_csrf(request: Request) -> None:
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get("X-CSRF-Token")
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="Invalid security token. Reload the page and try again.")
