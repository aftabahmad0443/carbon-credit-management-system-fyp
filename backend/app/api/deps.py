"""Shared API dependencies used by the route modules."""

from __future__ import annotations

from typing import Optional

from fastapi import Header, Request

from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.sessions import clear_session_cookies, set_session_cookies


def session_settings() -> Settings:
    return get_settings()


def optional_authorization_header(authorization: Optional[str] = Header(default=None)) -> Optional[str]:
    return authorization


__all__ = [
    "session_settings",
    "optional_authorization_header",
    "set_session_cookies",
    "clear_session_cookies",
    "ApiError",
    "Request",
]
