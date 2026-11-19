"""Health endpoints: is the app up, can it reach the database, are the AI models loaded?"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.responses import ok
from app.services.supabase_client import SupabaseNotConfigured, ping
from app.services.supabase_client import _use_local_db  # noqa: PLC2701 - small internal helper

logger = logging.getLogger("carbon.health")

router = APIRouter(tags=["Health"])


@router.get("/health")
def health(settings: Settings = Depends(get_settings)) -> dict:
    """Liveness + configuration check. Never returns secret values."""
    return ok(
        {
            "status": "ok",
            "service": "AI-Powered Blockchain-Based Carbon Credit Management System",
            "configuration": {
                "supabase_configured": bool(settings.supabase_url and settings.supabase_key),
                "missing_configuration": settings.missing_keys(),
            },
        }
    )


@router.get("/health/models")
def models_health() -> dict:
    """Which trained AI models are loaded, from where, and with which schema.

    Read-only and safe to expose: it reports artifact file names and expected
    feature names, never credentials or absolute server paths. When a model is
    unavailable the reason (missing file / corrupt / schema mismatch) is included
    so an operator can fix it without reading server logs.
    """
    from app.services.ai.model_manager import get_model_manager

    report = get_model_manager().status()
    loaded = sum(1 for entry in report if entry.get("loaded"))
    return ok(
        {
            "status": "ok" if loaded == len(report) else "degraded",
            "loaded": loaded,
            "total": len(report),
            "models": report,
        }
    )


@router.get("/health/database")
def database_health(settings: Settings = Depends(get_settings)) -> dict:
    """Read-only connectivity check against the existing database."""
    try:
        details = ping(settings)
    except SupabaseNotConfigured as exc:
        return ok({"status": "error", "database": "unreachable", "detail": str(exc)})
    except Exception as exc:  # noqa: BLE001 - health endpoints report, never raise
        logger.warning("Database health check failed: %s", exc)
        return ok({"status": "error", "database": "unreachable", "detail": str(exc)})

    reachable = details.get("table_probe_reachable", False)
    return ok(
        {
            "status": "ok" if reachable else "degraded",
            # Report the backend actually in use, not a hardcoded label: with
            # DATABASE_BACKEND=sqlite the probe reads the bundled SQLite store,
            # and calling it "supabase-postgrest" misled operators.
            "database": "sqlite-local" if _use_local_db() else "supabase-postgrest",
            "reachable": reachable,
            "details": details,
        }
    )
