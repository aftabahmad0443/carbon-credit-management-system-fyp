"""Response envelope helpers.

Every successful endpoint answers with ``{"success": true, "data": ...}`` so the
React dashboard can rely on one shape.
"""

from __future__ import annotations

from typing import Any


def ok(data: Any = None, message: str | None = None) -> dict:
    payload: dict = {"success": True, "data": data}
    if message:
        payload["message"] = message
    return payload
