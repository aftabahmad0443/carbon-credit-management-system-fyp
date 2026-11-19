"""Backwards-compatible facade over the AI integration layer.

Historically the routes imported ``app.services.ml_service``. That module's
responsibilities (locating artifacts, running inference, banding the risk score)
now live in the dedicated :mod:`app.services.ai` package. This module keeps the
old names working so nothing else has to change, and forwards to the new
services - all inference is real, none of it is re-implemented here.

Prefer importing from :mod:`app.services.ai.model_manager` in new code.
"""

from __future__ import annotations

from typing import Any, Dict

from app.services.ai import model_loader
from app.services.ai.model_loader import (  # re-exported for existing callers
    ModelCorruptError,
    ModelLoadError,
    ModelNotLoaded,
    ModelSchemaError,
    get_loader,
)
from app.services.ai.model_manager import get_model_manager
from app.services.ai.risk_scoring_service import band_for_score

# Re-exported so old imports such as ``ml_service.FRAUD_FEATURES`` keep working.
EMISSION_FEATURES = list(model_loader.EMISSION_SPEC.required_features)
FRAUD_FEATURES = list(model_loader.FRAUD_SPEC.required_features)
RISK_FEATURES = list(model_loader.RISK_SPEC.required_features)


def _band_for_score(score: float) -> dict:
    """Deprecated alias of the risk service's banding (kept for compatibility)."""
    from app.services.ai.risk_scoring_service import DECISIONS

    band = band_for_score(score)
    return {"band": band, **DECISIONS[band]}


def predict_emission(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Emission Prediction Model (trained XGB/RandomForest regressor pipeline)."""
    return get_model_manager().predict_emission(payload)


def detect_fraud(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Fraud / Anomaly Detection Model (trained IsolationForest pipeline)."""
    return get_model_manager().detect_fraud(payload)


def compute_risk_score(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Human Behavior Change & Emission Risk Scoring Model + approved banding."""
    return get_model_manager().score_risk(payload)


__all__ = [
    "EMISSION_FEATURES",
    "FRAUD_FEATURES",
    "RISK_FEATURES",
    "ModelCorruptError",
    "ModelLoadError",
    "ModelNotLoaded",
    "ModelSchemaError",
    "band_for_score",
    "compute_risk_score",
    "detect_fraud",
    "get_loader",
    "predict_emission",
]
