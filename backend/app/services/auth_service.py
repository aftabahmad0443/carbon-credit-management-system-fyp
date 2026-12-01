"""Authentication & unique company onboarding service."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from app.core.config import Settings, get_settings
from app.core.errors import ApiError, upstream_error_message
from app.services.supabase_client import create_supabase_client, get_admin_client, is_auth_error

logger = logging.getLogger("carbon.auth")


def _generate_unique_company_id(existing_ids: set[str]) -> str:
    """Generate a collision-free platform ID like ORG-2026-739104."""
    year = datetime.now(timezone.utc).year
    for _ in range(25):
        candidate = f"ORG-{year}-{secrets.randbelow(900000) + 100000}"
        if candidate not in existing_ids:
            return candidate
    return f"ORG-{year}-{secrets.token_hex(4).upper()}"


def _session_payload(auth_response: Any) -> Dict[str, Any]:
    session = getattr(auth_response, "session", None)
    user = getattr(auth_response, "user", None)
    if session is None:
        return {
            "user": user,
            "access_token": None,
            "refresh_token": None,
            "expires_in": None,
            "needs_email_confirmation": True,
        }
    return {
        "user": user,
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
        "expires_in": session.expires_in,
        "needs_email_confirmation": False,
    }


def _public_user(user: Any) -> Dict[str, Any]:
    metadata = dict(getattr(user, "user_metadata", None) or {})
    return {
        "id": str(getattr(user, "id", "")),
        "company_id": str(metadata.get("company_id") or ""),
        "email": str(getattr(user, "email", "") or ""),
        "full_name": str(metadata.get("full_name") or ""),
        "phone": str(metadata.get("phone") or ""),
        "district": str(metadata.get("district") or ""),
        "province": str(metadata.get("province") or ""),
        "organization": str(metadata.get("organization") or ""),
        "registration_number": str(metadata.get("registration_number") or ""),
        "industry_type": str(metadata.get("industry_type") or "manufacturing"),
        "organization_size": str(metadata.get("organization_size") or "medium"),
        "email_confirmed": bool(getattr(user, "email_confirmed_at", None)),
        "created_at": str(getattr(user, "created_at", "") or ""),
        "last_sign_in_at": str(getattr(user, "last_sign_in_at", "") or ""),
    }


def _prepare_unique_company(organization: str, registration_number: str) -> str:
    """Prevent duplicate companies and issue a unique platform company_id."""
    org_clean = organization.strip().lower()
    reg_clean = registration_number.strip().lower()
    existing_ids: set[str] = set()

    try:
        admin = get_admin_client()
        rows = admin.table("auth_users").select("id,user_metadata").execute().data or []
        for row in rows:
            meta = row.get("user_metadata") or {}
            cid = str(meta.get("company_id") or "").strip()
            if cid:
                existing_ids.add(cid)

            existing_org = str(meta.get("organization") or "").strip().lower()
            existing_reg = str(meta.get("registration_number") or "").strip().lower()
            if reg_clean and existing_reg and reg_clean == existing_reg:
                raise ApiError(
                    409,
                    "company_already_registered",
                    f"Company with registration/NTN number '{registration_number.strip()}' is already registered.",
                )
            if org_clean and existing_org and org_clean == existing_org:
                raise ApiError(
                    409,
                    "company_already_registered",
                    f"Company '{organization.strip()}' is already registered. Please sign in instead.",
                )
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.debug("Company uniqueness table check skipped: %s", exc)

    return _generate_unique_company_id(existing_ids)


def _raise_auth_error(exc: Exception, action: str) -> ApiError:
    message = upstream_error_message(exc)
    lowered = message.lower()
    if "already registered" in lowered or "already exists" in lowered:
        return ApiError(409, "email_in_use", "An account with that email already exists")
    if "invalid login credentials" in lowered or "invalid grant" in lowered:
        return ApiError(401, "invalid_credentials", "Email or password is incorrect")
    if "password" in lowered and ("weak" in lowered or "should be" in lowered):
        return ApiError(422, "weak_password", message)
    if "email" in lowered and "confirm" in lowered:
        return ApiError(403, "email_not_confirmed", "Confirm your email address before signing in")
    status = getattr(exc, "status", None)
    if isinstance(status, int) and 400 <= status < 500:
        return ApiError(400, "auth_failed", message)
    logger.warning("Supabase %s failed: %s", action, message)
    return ApiError(502, "auth_upstream_error", "Authentication service is unavailable")


def signup_user(email: str, password: str, metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Create a unique company account and assign a unique platform company_id."""
    meta = dict(metadata or {})
    company_id = _prepare_unique_company(
        str(meta.get("organization") or ""),
        str(meta.get("registration_number") or ""),
    )
    meta["company_id"] = company_id

    settings: Settings = get_settings()
    supabase = create_supabase_client(settings=settings)
    try:
        response = supabase.auth.sign_up(
            {"email": email, "password": password, "options": {"data": meta}}
        )
    except Exception as exc:  # noqa: BLE001
        if is_auth_error(exc) or getattr(exc, "status", None):
            raise _raise_auth_error(exc, "sign_up") from exc
        raise ApiError(502, "auth_upstream_error", upstream_error_message(exc)) from exc
    payload = _session_payload(response)
    user = payload.pop("user", None)
    return {"user": _public_user(user) if user else None, **payload}


def login_user(email: str, password: str) -> Dict[str, Any]:
    """Verify credentials and return a fresh session on an isolated client."""
    settings = get_settings()
    supabase = create_supabase_client(settings=settings)
    try:
        response = supabase.auth.sign_in_with_password({"email": email, "password": password})
    except Exception as exc:  # noqa: BLE001
        if is_auth_error(exc) or getattr(exc, "status", None):
            raise _raise_auth_error(exc, "sign_in") from exc
        raise ApiError(502, "auth_upstream_error", upstream_error_message(exc)) from exc
    payload = _session_payload(response)
    user = payload.pop("user", None)
    result = {"user": _public_user(user) if user else None, **payload}
    result["supabase"] = supabase
    return result


def refresh_session(refresh_token: str) -> Dict[str, Any]:
    """Exchange a refresh token for a new access token."""
    settings = get_settings()
    supabase = create_supabase_client(settings=settings)
    try:
        response = supabase.auth.refresh_session(refresh_token)
    except Exception as exc:  # noqa: BLE001
        if is_auth_error(exc) or getattr(exc, "status", None):
            raise ApiError(401, "invalid_refresh_token", "Your session has expired, please sign in again") from exc
        raise ApiError(502, "auth_upstream_error", upstream_error_message(exc)) from exc
    payload = _session_payload(response)
    user = payload.pop("user", None)
    return {"user": _public_user(user) if user else None, **payload}


def revoke_session(access_token: str) -> None:
    """Sign out server-side. Upstream failures are tolerated and logged."""
    settings = get_settings()
    supabase = create_supabase_client(access_token, settings)
    try:
        supabase.auth.sign_out()
    except Exception as exc:  # noqa: BLE001
        logger.info("Sign-out upstream call failed: %s", upstream_error_message(exc))


def change_password(current_user, current_password: str, new_password: str) -> None:
    """Prove knowledge of the current password, then update it in Supabase."""
    settings = get_settings()
    verifier = create_supabase_client(settings=settings)
    try:
        verifier.auth.sign_in_with_password(
            {"email": current_user.email, "password": current_password}
        )
    except Exception as exc:  # noqa: BLE001
        if is_auth_error(exc) or getattr(exc, "status", None):
            raise ApiError(401, "invalid_credentials", "Current password is incorrect") from exc
        raise ApiError(502, "auth_upstream_error", upstream_error_message(exc)) from exc
    supabase = create_supabase_client(current_user.access_token, settings)
    try:
        supabase.auth.update_user({"password": new_password})
    except Exception as exc:  # noqa: BLE001
        if is_auth_error(exc) or getattr(exc, "status", None):
            raise _raise_auth_error(exc, "update_user") from exc
        raise ApiError(502, "auth_upstream_error", upstream_error_message(exc)) from exc


def update_profile(current_user, attributes: Dict[str, Any]) -> Dict[str, Any]:
    """Merge profile fields into Supabase user metadata and return the user."""
    settings = get_settings()
    supabase = create_supabase_client(current_user.access_token, settings)
    merged = {**current_user.metadata, **{k: v for k, v in attributes.items() if v is not None}}
    try:
        response = supabase.auth.update_user({"data": merged})
    except Exception as exc:  # noqa: BLE001
        if is_auth_error(exc) or getattr(exc, "status", None):
            raise _raise_auth_error(exc, "update_profile") from exc
        raise ApiError(502, "auth_upstream_error", upstream_error_message(exc)) from exc
    user = getattr(response, "user", None)
    return _public_user(user) if user else _public_user(current_user)


def fetch_user(current_user) -> Dict[str, Any]:
    settings = get_settings()
    supabase = create_supabase_client(current_user.access_token, settings)
    try:
        response = supabase.auth.get_user(current_user.access_token)
    except Exception as exc:  # noqa: BLE001
        raise ApiError(502, "auth_upstream_error", upstream_error_message(exc)) from exc
    user = getattr(response, "user", None)
    return _public_user(user) if user else _public_user(current_user)


def issue_session_tokens(
    user_id: str, access_token: str, refresh_token: Optional[str]
) -> Tuple[str, Optional[str]]:
    """Mint the backend's signed session cookie values for a Supabase session."""
    from app.core.security import create_token

    settings = get_settings()
    session_token = create_token(
        {"sub": user_id, "sat": access_token},
        settings.jwt_secret,
        settings.access_token_minutes * 60,
    )
    refresh_value = None
    if refresh_token:
        refresh_value = create_token(
            {"sub": user_id, "srt": refresh_token, "typ": "refresh"},
            settings.jwt_secret,
            settings.refresh_token_days * 86400,
        )
    return session_token, refresh_value