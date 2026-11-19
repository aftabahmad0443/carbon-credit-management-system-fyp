"""Application middleware: request logging and cookie CSRF protection."""

from __future__ import annotations

import logging
import time

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.config import get_settings
from app.core.errors import error_payload
from app.core.sessions import enforce_origin_for_cookie_auth
logger = logging.getLogger("carbon.request")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Process-Time-Ms"] = f"{duration_ms:.1f}"
        logger.info(
            "%s %s -> %s (%.1f ms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response


class CookieCsrfMiddleware(BaseHTTPMiddleware):
    """Reject cross-site cookie-authenticated mutations.

    Requests authenticated with an ``Authorization`` header are unaffected.
    """

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        try:
            enforce_origin_for_cookie_auth(request, settings)
        except PermissionError as exc:
            return JSONResponse(
                status_code=403,
                content=error_payload("origin_not_allowed", str(exc)),
            )
        return await call_next(request)
