"""Authentication & company registration endpoints."""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Header, Request, Response

from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.responses import ok
from app.core.security import TokenError, decode_token
from app.core.sessions import clear_session_cookies, set_session_cookies
from app.dependencies import CurrentUser, get_current_user
from app.schemas.auth_schema import LoginModel, RefreshModel, SignupModel
from app.services import auth_service

logger = logging.getLogger("carbon.auth.api")
router = APIRouter(prefix="/auth", tags=["Auth"])


def _issue_session(response: Response, settings: Settings, session: dict) -> dict:
    user = session.get("user") or {}
    access_token = session.get("access_token")
    refresh_token = session.get("refresh_token")
    if not access_token or not user.get("id"):
        return {
            "user": user,
            "access_token": None,
            "token_type": None,
            "expires_in": None,
            "needs_email_confirmation": True,
        }
    session_token, refresh_cookie = auth_service.issue_session_tokens(
        user["id"], access_token, refresh_token
    )
    set_session_cookies(response, settings, session_token, refresh_cookie)
    return {
        "user": user,
        "access_token": session_token,
        "token_type": "bearer",
        "expires_in": session.get("expires_in"),
        "needs_email_confirmation": False,
    }


@router.post("/signup")
def signup(
    data: SignupModel, response: Response, settings: Settings = Depends(get_settings)
) -> dict:
    metadata = {
        "full_name": data.full_name,
        "organization": data.organization,
        "registration_number": data.registration_number,
        "industry_type": data.industry_type,
        "organization_size": data.organization_size,
        "province": data.province,
        "district": data.district,
        "phone": data.phone,
    }
    session = auth_service.signup_user(data.email, data.password, metadata)
    payload = _issue_session(response, settings, session)
    message = (
        "Company account created. Check your email to confirm your address before signing in."
        if payload["needs_email_confirmation"]
        else "Company registered successfully"
    )
    return ok(payload, message=message)


@router.post("/login")
def login(
    data: LoginModel, response: Response, settings: Settings = Depends(get_settings)
) -> dict:
    session = auth_service.login_user(data.email, data.password)
    payload = _issue_session(response, settings, session)
    return ok(payload, message="Signed in successfully")


@router.post("/refresh")
def refresh(
    request: Request,
    response: Response,
    data: Optional[RefreshModel] = None,
    settings: Settings = Depends(get_settings),
) -> dict:
    token = (data.refresh_token if data else None) or request.cookies.get(settings.refresh_cookie_name)
    if not token:
        raise ApiError(401, "missing_refresh_token", "No refresh token supplied")
    try:
        payload = decode_token(token, settings.jwt_secret)
    except TokenError as exc:
        raise ApiError(401, "invalid_refresh_token", str(exc)) from exc
    if payload.get("typ") != "refresh":
        raise ApiError(401, "invalid_refresh_token", "Not a refresh token")
    session = auth_service.refresh_session(str(payload.get("srt", "")))
    result = _issue_session(response, settings, session)
    return ok(result, message="Session refreshed")


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    authorization: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> dict:
    token = request.cookies.get(settings.auth_cookie_name)
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if token:
        try:
            payload = decode_token(token, settings.jwt_secret)
        except TokenError:
            payload = None
        if payload:
            auth_service.revoke_session(str(payload.get("sat", "")))
    clear_session_cookies(response, settings)
    return ok({"signed_out": True}, message="Signed out")


@router.get("/me")
def me(current_user: CurrentUser = Depends(get_current_user)) -> dict:
    """Protected endpoint: proves a session works end to end."""
    return ok(
        {
            "user": auth_service.fetch_user(current_user),
            "session": {"authenticated": True, "role": current_user.role},
        }
    )