"""Model 3 - Human Behavior Change & Emission Risk Scoring service.

Wraps the trained risk regressor (``xgboost_risk_model.pkl``) exported by
``ai/training/train_models.py``. The artifact is a fitted Pipeline
(`ColumnTransformer` with one-hot for ``industry_type`` / ``organization_size`` /
``location`` / ``emission_trend`` plus ``StandardScaler`` for the numeric block,
then ``XGBRegressor``).

Confirmed from the training code:
- target  : ``risk_score`` in [0, 100]
- output  : a continuous score, clipped to [0, 100] at training-eval time
              (``np.clip(pipe.predict(X_te), 0, 100)``) - reproduced here.
- inputs  : 14 features (see ``RISK_SPEC``), several of which are themselves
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

import numpy as np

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


def _compute_shap_contributions(estimator: Any, row: Any, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Compute per-feature SHAP values for the XGBoost pipeline.

    Uses ``shap.TreeExplainer`` when the ``shap`` package is installed, and falls
    back to XGBoost's native TreeSHAP ``pred_contribs=True`` so real SHAP
    attributions are always returned without extra runtime failures.
    """
    try:
        if hasattr(estimator, "named_steps"):
            preprocessor = estimator.named_steps.get("preprocessor") or estimator.steps[0][1]
            regressor = estimator.named_steps.get("model") or estimator.steps[-1][1]
            transformed = preprocessor.transform(row)
            try:
                transformed_names = list(preprocessor.get_feature_names_out())
            except Exception:  # noqa: BLE001
                transformed_names = [f"feature_{i}" for i in range(transformed.shape[1])]
        else:
            regressor = estimator
            transformed = row.to_numpy()
            transformed_names = list(row.columns)

        if hasattr(transformed, "toarray"):
            transformed = transformed.toarray()

        shap_vals = None
        base_value = 0.0
        method = "TreeSHAP"

        try:
            import shap  # type: ignore

            explainer = shap.TreeExplainer(regressor)
            sv = explainer.shap_values(transformed)
            shap_vals = np.asarray(sv)[0]
            ev = explainer.expected_value
            base_value = float(np.asarray(ev).reshape(-1)[0])
            method = "shap.TreeExplainer"
        except Exception:  # noqa: BLE001
            import xgboost as xgb

            booster = regressor.get_booster()
            dmat = xgb.DMatrix(transformed)
            contribs = booster.predict(dmat, pred_contribs=True)[0]
            shap_vals = contribs[:-1]
            base_value = float(contribs[-1])
            method = "xgboost.TreeSHAP"

        # Aggregate one-hot encoded columns back to the original 14 input features
        grouped: Dict[str, float] = {feat: 0.0 for feat in FEATURES}
        for raw_name, val in zip(transformed_names, shap_vals):
            clean = raw_name.split("__", 1)[-1]
            matched = None
            for feat in sorted(FEATURES, key=len, reverse=True):
                if clean == feat or clean.startswith(f"{feat}_"):
                    matched = feat
                    break
            if matched:
                grouped[matched] += float(val)

        ranked = sorted(grouped.items(), key=lambda kv: abs(kv[1]), reverse=True)
        contributions = []
        for feat, val in ranked:
            impact = "increases_risk" if val > 0.05 else ("reduces_risk" if val < -0.05 else "neutral")
            contributions.append({
                "feature": feat,
                "value": payload.get(feat),
                "shap_value": round(val, 3),
                "impact": impact,
            })

        top_factors = contributions[:5]
        summary_parts = [
            f"{item['feature']} ({'+' if item['shap_value'] >= 0 else ''}{item['shap_value']})"
            for item in top_factors[:3]
        ]
        return {
            "method": method,
            "base_value": round(base_value, 2),
            "top_factors": top_factors,
            "all_factors": contributions,
            "summary": f"Top SHAP score drivers: {', '.join(summary_parts)}.",
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("SHAP attribution unavailable: %s", exc)
        return {
            "method": "unavailable",
            "base_value": None,
            "top_factors": [],
            "all_factors": [],
            "summary": "SHAP explainability unavailable for this model artifact.",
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
        shap_info = _compute_shap_contributions(model.estimator, row, payload)
        logger.info("Risk score %.2f -> %s (%.1f ms)", score, band, elapsed_ms)

        result: Dict[str, Any] = {
            "risk_score": score,
            "band": band,
            "model_used": model.filename,
            "model_type": model.estimator_type,
            "scored_at": datetime.now(timezone.utc).isoformat(),
            "inference_ms": round(elapsed_ms, 2),
            "shap_explainability": shap_info,
        }
        result.update(DECISIONS[band])
        if extra:
            result.update(extra)
        return result