"""Application entry point.

AI-Powered Blockchain-Based Carbon Credit Management System - backend API.
Covers configuration, database health, authentication, the three trained AI
models (emission prediction, fraud/anomaly detection, risk scoring), blockchain
credits, reporting and the chatbot.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging_config import configure_logging
from app.core.middleware import CookieCsrfMiddleware, RequestLoggingMiddleware
from app.core.responses import ok
from app.routes.auth import router as auth_router
from app.routes.chatbot import router as chatbot_router
from app.routes.credits import router as credits_router
from app.routes.emissions import router as emissions_router
from app.routes.health import router as health_router
from app.routes.reports import router as reports_router
from app.routes.users import router as users_router

configure_logging()
settings = get_settings()
logger = logging.getLogger("carbon.startup")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Load the trained models once at startup.

    A model failure is logged loudly but never raised: the backend must still
    serve authentication, credits and reporting. ``GET /health/models`` reports
    exactly which artifact is missing or mismatched.
    """
    from app.services.ai.model_manager import get_model_manager

    try:
        readiness = get_model_manager().warm_up()
        logger.info("AI model readiness: %s", readiness)
    except Exception:  # noqa: BLE001 - startup must not be blocked by AI issues
        logger.exception("AI model warm-up failed; the API will still start")
    yield


app = FastAPI(
    title="AI-Powered Blockchain-Based Carbon Credit Management System",
    description="Carbon credit management API: authentication, AI models and data services.",
    version="0.3.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(CookieCsrfMiddleware)
app.add_middleware(RequestLoggingMiddleware)
register_exception_handlers(app)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(emissions_router)
app.include_router(credits_router)
app.include_router(reports_router)
app.include_router(chatbot_router)

# (Unrelated legacy 'farmers' route removed - not part of the FYP proposal.)


@app.get("/")
def root() -> dict:
    """Service banner. Also proves the app object is serving requests."""
    return ok(
        {
            "service": "AI-Powered Blockchain-Based Carbon Credit Management System",
            "version": app.version,
            "docs": "/docs",
        }
    )
