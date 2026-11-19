"""Session token helpers.

Application sessions are signed with HMAC-SHA256 using the ``JWT_SECRET``
environment value. The payload carries the Supabase access token, so the
backend can talk to Supabase as the authenticated user while every request
keeps its own client instance.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional, Tuple

ALGORITHM = "HS256"


class TokenError(Exception):
    """Raised when a session token is missing, malformed, tampered with or expired."""


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _sign(message: bytes, secret: str) -> bytes:
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).digest()


def create_token(payload: Dict[str, Any], secret: str, expires_in_seconds: int) -> str:
    if not secret:
        raise TokenError("Signing secret is not configured")

    now = int(time.time())
    body = dict(payload)
    body.update({"iat": now, "exp": now + int(expires_in_seconds)})

    header = {"alg": ALGORITHM, "typ": "JWT"}
    segments = [
        _b64encode(json.dumps(header, separators=(",", ":")).encode("utf-8")),
        _b64encode(json.dumps(body, separators=(",", ":")).encode("utf-8")),
    ]
    signing_input = ".".join(segments).encode("ascii")
    return f"{segments[0]}.{segments[1]}.{_b64encode(_sign(signing_input, secret))}"


def decode_token(token: str, secret: str) -> Dict[str, Any]:
    if not token:
        raise TokenError("Missing session token")
    if not secret:
        raise TokenError("Signing secret is not configured")

    parts = token.split(".")
    if len(parts) != 3:
        raise TokenError("Malformed session token")

    header_segment, payload_segment, signature_segment = parts
    signing_input = f"{header_segment}.{payload_segment}".encode("ascii")

    try:
        signature = _b64decode(signature_segment)
        payload = json.loads(_b64decode(payload_segment))
        header = json.loads(_b64decode(header_segment))
    except (ValueError, json.JSONDecodeError) as exc:
        raise TokenError("Malformed session token") from exc

    if header.get("alg") != ALGORITHM:
        raise TokenError("Unsupported token algorithm")
    if not hmac.compare_digest(signature, _sign(signing_input, secret)):
        raise TokenError("Invalid token signature")
    if int(payload.get("exp", 0)) < int(time.time()):
        raise TokenError("Session token expired")
    if not payload.get("sub"):
        raise TokenError("Session token is missing a subject")

    return payload


def subject_of(token: str, secret: str) -> str:
    payload = decode_token(token, secret)
    return str(payload["sub"])


def split_credentials(token: str, secret: str) -> Tuple[str, str]:
    """Return ``(user_id, supabase_access_token)`` from a signed session token."""
    payload = decode_token(token, secret)
    supabase_token = payload.get("sat")
    if not supabase_token:
        raise TokenError("Session token is missing the Supabase access token")
    return str(payload["sub"]), str(supabase_token)
