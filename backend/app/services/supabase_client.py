"""Supabase access.

The previous module created a single global client and reused it for every
login. The Supabase SDK stores the signed-in session on the client and rewrites
its Authorization header, so a shared client can leak one user's session into
another user's request. This module keeps the same SDK and the same
``SUPABASE_URL`` / ``SUPABASE_KEY`` configuration, but every authenticated
request now gets its own client instance.

Existing callers using ``app.config.supabase.supabase`` and
``app.database.supabase.supabase`` keep working through the admin client.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

import httpx
from supabase import Client, ClientOptions, create_client
from supabase_auth.errors import AuthApiError, AuthError

from app.core.config import Settings, get_settings

logger = logging.getLogger("carbon.supabase")

# The admin client is cached so callers that previously imported a shared
# ``supabase`` object keep working.
_admin_client: Optional[Client] = None


class SupabaseNotConfigured(RuntimeError):
    """Raised when SUPABASE_URL / SUPABASE_KEY are not usable."""


def _validate(settings: Settings) -> None:
    missing = [
        name
        for name, value in (("SUPABASE_URL", settings.supabase_url), ("SUPABASE_KEY", settings.supabase_key))
        if not value
    ]
    if missing:
        raise SupabaseNotConfigured(
            "Missing Supabase configuration: " + ", ".join(missing)
        )


def _use_local_db() -> bool:
    """True when the app should use the bundled SQLite store instead of Supabase.

    Enabled by ``DATABASE_BACKEND=sqlite`` (see .env). Used because the Supabase
    project in .env no longer resolves in DNS, which made every signup/login
    return HTTP 502.
    """
    return os.getenv("DATABASE_BACKEND", "supabase").strip().lower() == "sqlite"


def create_supabase_client(
    access_token: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> Client:
    """Create a Supabase client, optionally bound to a user's access token.

    ``persist_session`` and ``auto_refresh_token`` are disabled so a request
    never carries another request's session and no background refresh thread is
    started per request.

    When ``DATABASE_BACKEND=sqlite`` this returns the local SQLite-backed client
    (same method surface) so the whole app runs offline.
    """
    if _use_local_db():
        from app.services.local_db import LocalSupabaseClient

        return LocalSupabaseClient(access_token)  # type: ignore[return-value]

    settings = settings or get_settings()
    _validate(settings)

    options = ClientOptions()
    options.auto_refresh_token = False
    options.persist_session = False
    client = create_client(settings.supabase_url, settings.supabase_key, options)
    if access_token:
        attach_session(client, access_token)
    return client

def attach_session(client: Client, access_token: str) -> None:
    """Bind an existing access token to a fresh client.

    ``client.auth.get_session()`` is read by SDK calls such as ``update_user`` and
    ``sign_out``, so the token must be registered on the auth client as well as on
    PostgREST. ``persist_session=False`` keeps it in memory for this request only.
    """
    if not access_token:
        return
    client.auth.set_session(access_token, "")  # token only; no refresh token stored
    client.postgrest.auth(access_token)
    client.auth._headers["Authorization"] = f"Bearer {access_token}"


def get_admin_client() -> Client:
    """Shared client for trusted server-side work (no user session attached)."""
    global _admin_client
    if _admin_client is None:
        _admin_client = create_supabase_client()
    return _admin_client


def reset_admin_client() -> None:
    """Drop the cached admin client (used by tests)."""
    global _admin_client
    _admin_client = None


def _ping_local_db() -> dict:
    """Read-only connectivity probe against the bundled SQLite store.

    Used when ``DATABASE_BACKEND=sqlite``: the Supabase HTTP probe below would
    always fail in that mode (the Supabase host is unreachable by design), which
    made ``/health/database`` report the working local database as unavailable.
    """
    from app.services.local_db import _connect, init_db

    try:
        init_db()
        with _connect() as conn:
            conn.execute("select 1 from auth_users limit 1").fetchone()
    except Exception as exc:  # noqa: BLE001 - reported, never raised
        raise SupabaseNotConfigured(f"Local database unreachable: {exc}") from exc

    return {
        "postgrest_status": 200,
        "table_probe_status": 200,
        "table_probe_reachable": True,
    }


def ping(settings: Optional[Settings] = None, timeout: float = 10.0) -> dict:
    """Read-only connectivity probe against the database actually in use.

    With ``DATABASE_BACKEND=sqlite`` this probes the local store; otherwise it
    uses the PostgREST root plus a zero-width select against an existing table
    (``farmers``). All calls are read-only.
    """
    settings = settings or get_settings()

    if _use_local_db():
        return _ping_local_db()

    _validate(settings)

    headers = {"apikey": settings.supabase_key}
    url = f"{settings.supabase_url}/rest/v1/"
    table_url = f"{settings.supabase_url}/rest/v1/farmers"

    try:
        with httpx.Client(timeout=timeout) as client:
            root = client.get(url, headers=headers)
            table = client.get(
                table_url,
                headers={**headers, "Range": "0-0", "Prefer": "count=exact"},
                params={"select": "*"},
            )
    except httpx.HTTPError as exc:
        raise SupabaseNotConfigured(f"Database unreachable: {exc}") from exc

    if root.status_code >= 500 or table.status_code >= 500:
        raise SupabaseNotConfigured(
            f"Database returned {root.status_code}/{table.status_code}"
        )

    return {
        "postgrest_status": root.status_code,
        "table_probe_status": table.status_code,
        "table_probe_reachable": table.status_code < 400,
    }


def is_auth_error(exc: Exception) -> bool:
    """True for Supabase auth errors (including test stand-ins)."""
    return isinstance(exc, (AuthApiError, AuthError)) or hasattr(exc, "status")


def auth_error_status(exc: Exception, default: int = 401) -> int:
    status = getattr(exc, "status", None)
    return status if isinstance(status, int) and status >= 400 else default
