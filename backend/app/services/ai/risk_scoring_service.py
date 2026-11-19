"""Model 3 - Human Behavior Change & Emission Risk Scoring service.

Wraps the trained risk regressor (``xgboost_risk_model.pkl``) exported by
``ai/training/train_models.py``. The artifact is a fitted Pipeline
(`ColumnTransformer` with one-hot for ``industry_type`` / ``organization_size`` /
``location`` / ``emission_trend`` plus ``StandardScaler`` for the numeric block,
then ``XGBRegressor``).

Confirmed from the training code:
  * target  : ``risk_score`` in [0, 100]
  * output  : a continuous score, clipped to [0, 100] at training-eval time
              (``np.clip(pipe.predict(X_te), 0, 100)``) - reproduced here.
  * inputs  : 14 features (see ``RISK_SPEC``), several of which are themselves
              AI/behaviour-derived (``predicted_emissions``, ``fraud_flag``,
              ``anomaly_score``, ``challenge_completion_rate``, ``behavior_score``,
              ``penalty_history``, ``carbon_credits_owned``).

The score -> band mapping is **business logic**, applied here in the backend
service layer, never by altering the model. Bands (proposal section 7):

    0-30 Excellent | 31-50 Alert | 51-70 Dangerous | 71-100 Critical
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.services.ai import model_loader
from app.services.ai.features import build_row, clip

logger = logging.getLogger("carbon.ml.risk")

FEATURES: List[str] = list(model_loader.RISK_SPEC.required_features)
SCORE_MIN, SCORE_MAX = 0.0, 100.0

#: Approved risk bands. Do not re-tune without a product decision.
BAND_EXCELLENT = "Excellent"
BAND_ALERT = "Alert"
BAND_DANGEROUS = "Dangerous"
BAND_CRITICAL = "Critical"


def band_for_score(score: float) -> str:
    """Map a 0-100 score onto the approved four-band scale."""
    if score <= 30:
        return BAND_EXCELLENT
    if score <= 50:
        return BAND_ALERT
    if score <= 70:
        return BAND_DANGEROUS
    return BAND_CRITICAL


#: Business action per band. The model predicts the score; this layer interprets it.
DECISIONS: Dict[str, Dict[str, Any]] = {
    BAND_EXCELLENT: {
        "decision": "Reward: bonus carbon credits + digital Excellence Certificate (NFT).",
        "reward_credits": 50.0,
        "penalty_credits": None,
        "grace_period_days": None,
    },
    BAND_ALERT: {
        "decision": "Alert sent with personalized improvement challenges to bring the score down.",
        "reward_credits": None,
        "penalty_credits": None,
        "grace_period_days": None,
    },
    BAND_DANGEROUS: {
        "decision": (
            "Penalty grace period issued via smart contract. Penalty is cancelled if the "
            "score improves within the window, otherwise it is auto-enforced."
        ),
        "reward_credits": None,
        "penalty_credits": None,
        "grace_period_days": 45,
    },
    BAND_CRITICAL: {
        "decision": "Immediate penalty: carbon credits burned.",
        "reward_credits": None,
        "penalty_credits": 50.0,
        "grace_period_days": None,
    },
}


class RiskScoringService:
    """Runs real risk-score inference and applies the approved banding."""

    key = "risk"

    def __init__(self, loader: model_loader.ModelLoader | None = None) -> None:
        self._loader = loader or model_loader.get_loader()

    def score(self, payload: Dict[str, Any], *, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        model = self._loader.get(self.key)
        row = build_row(model, payload, FEATURES)

        started = time.perf_counter()
        try:
            raw = float(model.estimator.predict(row)[0])
        except Exception as exc:  # noqa: BLE001 - surfaced, never faked
            logger.exception("Risk inference failed")
            raise model_loader.ModelLoadError(
                f"Risk model inference failed: {type(exc).__name__}: {exc}"
            ) from exc
        elapsed_ms = (time.perf_counter() - started) * 1000

        if raw != raw:  # NaN guard
            raise model_loader.ModelLoadError("Risk model returned a non-numeric score.")

        score = round(clip(raw, SCORE_MIN, SCORE_MAX), 2)
        band = band_for_score(score)
        logger.info("Risk score %.2f -> %s (%.1f ms)", score, band, elapsed_ms)

        result: Dict[str, Any] = {
            "risk_score": score,
            "band": band,
            "model_used": model.filename,
            "model_type": model.estimator_type,
            "scored_at": datetime.now(timezone.utc).isoformat(),
            "inference_ms": round(elapsed_ms, 2),
        }
        result.update(DECISIONS[band])
        if extra:
            result.update(extra)
        return result
