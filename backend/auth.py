"""Session auth: dispatcher (write) vs observer (read-only)."""
from __future__ import annotations

import os
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse

WRITE_USERS = {"dispatcher"}
READ_USERS = {"observer"}
ALL_USERS = {
    "dispatcher": "drydock",
    "observer": "drydock",
}

SESSION_KEY = "drydock_user"
ROLE_KEY = "drydock_role"


def user_can_write(username: str | None) -> bool:
    return bool(username and username in WRITE_USERS)


def user_can_read(username: str | None) -> bool:
    return bool(username and username in ALL_USERS)


def session_user(request: Request) -> str | None:
    return request.session.get(SESSION_KEY)


def session_role(request: Request) -> str | None:
    return request.session.get(ROLE_KEY)


def require_login(request: Request) -> RedirectResponse | None:
    if not user_can_read(session_user(request)):
        return RedirectResponse("/login", status_code=303)
    return None


def require_write(request: Request) -> JSONResponse | None:
    if not user_can_write(session_user(request)):
        return JSONResponse({"ok": False, "error": "只读账号不可改写库"}, status_code=403)
    return None


def session_middleware_kwargs() -> dict[str, Any]:
    secret = os.environ.get("DRYDOCK_SESSION_SECRET", "drydock-steel-rail-session-2026")
    return {"secret_key": secret, "https_only": False, "same_site": "lax"}


def login_user(request: Request, username: str, password: str) -> tuple[bool, str]:
    expected = ALL_USERS.get(username)
    if not expected or password != expected:
        return False, "账号或口令不符"
    request.session[SESSION_KEY] = username
    request.session[ROLE_KEY] = "write" if username in WRITE_USERS else "read"
    return True, "ok"


def logout_user(request: Request) -> None:
    request.session.clear()


def audit_actor(request: Request) -> str:
    return session_user(request) or "anonymous"


def auth_context(request: Request) -> dict[str, Any]:
    user = session_user(request)
    return {
        "username": user or "",
        "role": session_role(request) or "",
        "can_write": user_can_write(user),
    }