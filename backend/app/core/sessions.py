"""Cookie helpers for the session, plus a lightweight CSRF guard.

The session cookie is HttpOnly so browser JavaScript can never read it. Because
cookies are attached automatically by the browser, every state-changing request
must also come from an allowed origin (or send the token as a Bearer header,
which browsers never attach automatically).
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

from fastapi import Request, Response

from app.core.config import Settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def is_origin_allowed(origin: Optional[str], settings: Settings) -> bool:
    if not origin:
        return False
    parsed = urlparse(origin)
    host = f"{parsed.scheme}://{parsed.netloc}"
    return host in settings.cors_origins


def enforce_origin_for_cookie_auth(request: Request, settings: Settings) -> None:
    """Cross-site request protection for cookie-authenticated mutations."""
    if request.method.upper() in SAFE_METHODS:
        return

    # A Bearer token cannot be attached by a browser implicitly, so it is not
    # exposed to CSRF and does not need an origin check.
    if request.headers.get("authorization"):
        return

    has_session_cookie = bool(
        request.cookies.get(settings.auth_cookie_name)
        or request.cookies.get(settings.refresh_cookie_name)
    )
    if not has_session_cookie:
        return

    origin = request.headers.get("origin")
    if origin is None:
        # Same-origin form posts and non-browser clients (curl, tests).
        return
    if not is_origin_allowed(origin, settings):
        raise PermissionError(f"Origin '{origin}' is not allowed to use cookie authentication")


def set_session_cookies(
    response: Response,
    settings: Settings,
    session_token: str,
    refresh_token: Optional[str] = None,
) -> None:
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=session_token,
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    if refresh_token:
        response.set_cookie(
            key=settings.refresh_cookie_name,
            value=refresh_token,
            max_age=settings.refresh_token_days * 86400,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            path="/",
        )


def clear_session_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(settings.auth_cookie_name, path="/")
    response.delete_cookie(settings.refresh_cookie_name, path="/")
