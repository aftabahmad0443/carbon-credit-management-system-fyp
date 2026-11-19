"""FastAPI dependencies for authentication and authorization."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from fastapi import Depends, Header, Request
from supabase import Client

from app.core.config import Settings, get_settings
from app.core.errors import ApiError, upstream_error_message
from app.core.security import TokenError, split_credentials
from app.services.supabase_client import create_supabase_client, is_auth_error


@dataclass
class CurrentUser:
    """The authenticated caller for the current request."""

    id: str
    email: str = ""
    full_name: str = ""
    role: str = "user"
    access_token: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    supabase: Optional[Client] = None

    @property
    def display_name(self) -> str:
        return self.full_name or self.email

    def as_public_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "full_name": self.full_name,
            "role": self.role,
        }


def _extract_token(request: Request, settings: Settings, bearer: Optional[str]) -> str:
    if bearer:
        return bearer.strip()
    cookie_token = request.cookies.get(settings.auth_cookie_name)
    return cookie_token.strip() if cookie_token else ""


def _user_from_response(user_response: Any, access_token: str, supabase: Client) -> CurrentUser:
    user = getattr(user_response, "user", None) or user_response
    metadata = dict(getattr(user, "user_metadata", None) or {})
    app_metadata = dict(getattr(user, "app_metadata", None) or {})
    return CurrentUser(
        id=str(getattr(user, "id", "")),
        email=str(getattr(user, "email", "") or ""),
        full_name=str(metadata.get("full_name") or ""),
        role=str(app_metadata.get("role") or "user"),
        access_token=access_token,
        metadata=metadata,
        supabase=supabase,
    )


def get_current_user(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    """Resolve the caller from a signed session token (Bearer header or cookie).

    The session token is verified locally, then the embedded Supabase access
    token is validated against Supabase Auth so revoked sessions stop working.
    """
    bearer = None
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() != "bearer" or not value.strip():
            raise ApiError(401, "invalid_authorization_header", "Use 'Authorization: Bearer <token>'")
        bearer = value

    token = _extract_token(request, settings, bearer)
    if not token:
        raise ApiError(401, "not_authenticated", "Authentication required")

    try:
        user_id, supabase_token = split_credentials(token, settings.jwt_secret)
    except TokenError as exc:
        raise ApiError(401, "invalid_session", str(exc)) from exc

    supabase = create_supabase_client(supabase_token, settings)
    try:
        response = supabase.auth.get_user(supabase_token)
    except Exception as exc:  # noqa: BLE001 - converted to a controlled 401
        if is_auth_error(exc):
            raise ApiError(401, "invalid_session", "Session is no longer valid") from exc
        raise ApiError(502, "database_unavailable", upstream_error_message(exc)) from exc

    if response is None or getattr(response, "user", None) is None:
        raise ApiError(401, "invalid_session", "Session is no longer valid")

    current_user = _user_from_response(response, supabase_token, supabase)
    if str(current_user.id) != str(user_id):
        raise ApiError(401, "invalid_session", "Session subject mismatch")
    return current_user


def require_role(*roles: str):
    """Dependency factory for role-based authorization.

    ``user`` is the only role that exists today; the hook is here so later
    milestones can protect endpoints without restructuring authentication.
    """
    allowed = {role.lower() for role in roles}

    def dependency(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if allowed and current_user.role.lower() not in allowed:
            raise ApiError(403, "insufficient_role", "Your account cannot access this resource")
        return current_user

    return dependency


def get_optional_user(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> Optional[CurrentUser]:
    try:
        return get_current_user(request, authorization, settings)
    except ApiError:
        return None
