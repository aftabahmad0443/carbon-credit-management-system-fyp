"""Emission prediction, fraud detection and risk-scoring endpoints.

These routes are a thin HTTP layer over the AI services in
``app.services.ai``. Everything they should never do - loading artifacts,
feature ordering, banding - lives in that package. Each model stays
independently callable, and there is one composed endpoint that chains them only
where the real feature dependencies allow it.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from app.core.errors import ApiError
from app.core.responses import ok
from app.dependencies import CurrentUser, get_current_user
from app.schemas.emission_schema import (
    EmissionPredictionRequest,
    FraudCheckRequest,
    RiskScoreRequest,
)
from app.services.ai.fraud_detection_service import FraudDetectionService
from app.services.ai.model_loader import ModelLoadError, ModelNotLoaded
from app.services.ai.model_manager import get_model_manager

logger = logging.getLogger("carbon.api.emissions")

router = APIRouter(prefix="/emissions", tags=["Emissions & AI Models"])


def _save(user: CurrentUser, kind: str, payload: dict, result: dict) -> dict | None:
    """Persist every model run so reports and the chatbot have real data.

    A failed write must never fail the prediction the user just requested, but it
    must not disappear silently either: the failure is logged with the kind and
    the user id so it is diagnosable. Returns the stored row when available.
    """
    try:
        response = (
            user.supabase.table("emission_records")
            .insert({"user_id": user.id, "kind": kind, "input": payload, "result": result})
            .execute()
        )
        return (response.data or [None])[0]
    except Exception as exc:  # noqa: BLE001 - persistence must not break inference
        logger.exception("Could not persist %s result for user %s: %s", kind, user.id, exc)
        return None


def _run(fn, *args, **kwargs) -> dict:
    """Run an AI service, mapping failures onto precise HTTP statuses."""
    try:
        return fn(*args, **kwargs)
    except ModelNotLoaded as exc:
        # Artifact missing -> operator action required, not the caller's fault.
        raise ApiError(503, "model_not_loaded", str(exc)) from exc
    except ModelLoadError as exc:
        # Corrupt/schema-mismatched artifact or failed inference.
        logger.error("Model error: %s", exc)
        raise ApiError(503, "model_unavailable", str(exc)) from exc


@router.post("/predict")
def predict_emission(
    data: EmissionPredictionRequest,
    current_user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Emission Prediction Model 1 (trained XGB/RandomForest regressor)."""
    payload = data.model_dump()
    result = _run(get_model_manager().predict_emission, payload)
    record = _save(current_user, "prediction", payload, result)
    if record and record.get("id"):
        result["record_id"] = record["id"]
    return ok(result)


@router.post("/fraud-check")
def fraud_check(
    data: FraudCheckRequest,
    current_user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Model 2 - Fraud, Anomaly & Double-Counting Detection."""
    payload = data.model_dump()
    prior_records = (
        current_user.supabase.table("emission_records")
        .select("id,input,created_at")
        .eq("user_id", current_user.id)
        .eq("kind", "fraud")
        .order("created_at", desc=True)
        .limit(50)
        .execute()
        .data
        or []
    )
    fraud_service = FraudDetectionService()
    result = _run(fraud_service.check, payload, prior_records=prior_records)
    record = _save(current_user, "fraud", payload, result)
    if record and record.get("id"):
        result["record_id"] = record["id"]
    return ok(result)


@router.post("/risk-score")
def risk_score(
    data: RiskScoreRequest,
    current_user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Model 3 - Human Behavior Change & Emission Risk Scoring (with SHAP).

    Applies the proposal's reward/penalty bands on top of the model's output
    (0-30 Excellent, 31-50 Alert, 51-70 Dangerous, 71-100 Critical) in the
    service layer - the model itself is never modified.
    """
    payload = data.model_dump()
    result = _run(get_model_manager().score_risk, payload)
    record = _save(current_user, "risk", payload, result)
    if record and record.get("id"):
        result["record_id"] = record["id"]
    return ok(result)


@router.get("/latest")
def latest(current_user: CurrentUser = Depends(get_current_user)) -> dict:
    """Latest stored prediction / risk / fraud result for the dashboard cards."""
    rows = (
        current_user.supabase.table("emission_records")
        .select("id,kind,input,result,created_at")
        .eq("user_id", current_user.id)
        .order("created_at", desc=True)
        .limit(60)
        .execute()
        .data
        or []
    )
    out = {"prediction": None, "risk": None, "fraud": None}
    for r in rows:
        kind = r.get("kind")
        if kind in out and out[kind] is None:
            out[kind] = r
    return ok(out)


@router.get("/history")
def history(
    kind: str | None = None,
    limit: int = 50,
    current_user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Owner-scoped prediction history, optionally filtered by kind."""
    if kind is not None and kind not in {"prediction", "fraud", "risk"}:
        raise ApiError(422, "invalid_kind", "kind must be one of prediction, fraud, risk")
    limit = max(1, min(int(limit), 200))
    query = (
        current_user.supabase.table("emission_records")
        .select("id,kind,input,result,created_at")
        .eq("user_id", current_user.id)
    )
    if kind:
        query = query.eq("kind", kind)
    rows = query.order("created_at", desc=True).limit(limit).execute().data or []
    return ok(rows)


@router.get("/models")
def models_status(current_user: CurrentUser = Depends(get_current_user)) -> dict:
    """Authenticated view of which trained models are loaded and their schemas."""
    return ok(get_model_manager().status())