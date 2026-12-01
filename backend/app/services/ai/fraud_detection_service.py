"""Model 2 - Fraud / Anomaly Detection service (with Double-Counting check).

The exported artifact (``isolation_forest_fraud.pkl``) is a fitted Pipeline
(`ColumnTransformer` scaler + ``IsolationForest``). It is **unsupervised**: the
training code trains only on the normal population, so its output is an *anomaly*
signal, never a supervised fraud probability.

In addition to IsolationForest statistical anomaly detection, this service checks
for **double-counting** (duplicate/repeated emission claims against the caller's
historical submissions) as specified in the project proposal.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.services.ai import model_loader
from app.services.ai.features import derive_fraud_features, frame_from_features

logger = logging.getLogger("carbon.ml.fraud")

#: Raw inputs the endpoint accepts (the remaining column is engineered here).
INPUT_FIELDS: List[str] = [
    "predicted_emissions",
    "reported_emissions",
    "carbon_credits_owned",
    "credits_bought",
    "credits_sold",
    "transaction_frequency",
]

#: The full feature order the model was trained on.
FEATURES: List[str] = list(model_loader.FRAUD_SPEC.required_features)


def detect_double_counting(
    payload: Dict[str, Any], prior_records: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """Detect duplicate or near-identical emission claims (double counting)."""
    if not prior_records:
        return {"double_counting_detected": False, "double_counting_reason": None}

    rep = float(payload.get("reported_emissions", 0.0))
    pred = float(payload.get("predicted_emissions", 0.0))
    owned = float(payload.get("carbon_credits_owned", 0.0))

    for rec in prior_records:
        prev_in = rec.get("input") or {}
        try:
            prev_rep = float(prev_in.get("reported_emissions", -1))
            prev_pred = float(prev_in.get("predicted_emissions", -1))
            prev_owned = float(prev_in.get("carbon_credits_owned", -1))
        except (TypeError, ValueError):
            continue

        same_reported = abs(rep - prev_rep) <= 0.01 and rep > 0
        same_predicted = abs(pred - prev_pred) <= 0.01 and pred > 0
        same_owned = abs(owned - prev_owned) <= 0.01

        if same_reported and same_predicted and same_owned:
            return {
                "double_counting_detected": True,
                "double_counting_reason": (
                    f"Duplicate emission claim detected: identical reported ({rep:.2f} tCO2e) "
                    f"and predicted ({pred:.2f} tCO2e) values were already submitted in record "
                    f"{rec.get('id', 'previous')}."
                ),
            }
        if same_reported and same_predicted:
            return {
                "double_counting_detected": True,
                "double_counting_reason": (
                    f"Potential double counting: exact same reported ({rep:.2f} tCO2e) and "
                    f"predicted ({pred:.2f} tCO2e) emissions resubmitted."
                ),
            }

    return {"double_counting_detected": False, "double_counting_reason": None}


class FraudDetectionService:
    """Runs real anomaly inference with Isolation Forest + double-counting detection."""

    key = "fraud"

    def __init__(self, loader: model_loader.ModelLoader | None = None) -> None:
        self._loader = loader or model_loader.get_loader()

    def check(
        self,
        payload: Dict[str, Any],
        *,
        prior_records: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        model = self._loader.get(self.key)

        engineered = derive_fraud_features(payload)
        row = frame_from_features(engineered, FEATURES)

        started = time.perf_counter()
        try:
            prediction = int(model.estimator.predict(row)[0])
            score = float(model.estimator.decision_function(row)[0])
        except Exception as exc:  # noqa: BLE001 - surfaced, never faked
            logger.exception("Fraud inference failed")
            raise model_loader.ModelLoadError(
                f"Fraud model inference failed: {type(exc).__name__}: {exc}"
            ) from exc
        elapsed_ms = (time.perf_counter() - started) * 1000

        if score != score:  # NaN guard
            raise model_loader.ModelLoadError("Fraud model returned a non-numeric anomaly score.")

        dc = detect_double_counting(payload, prior_records)
        statistical_anomaly = prediction == -1
        is_anomaly = statistical_anomaly or dc["double_counting_detected"]
        percentage = engineered["emission_difference_percentage"]

        if dc["double_counting_detected"]:
            status = "double_counting_detected"
        elif statistical_anomaly:
            status = "anomaly_detected"
        else:
            status = "normal"

        logger.info(
            "Fraud check anomaly=%s double_counting=%s score=%.5f (%.1f ms)",
            is_anomaly,
            dc["double_counting_detected"],
            score,
            elapsed_ms,
        )

        return {
            "is_anomaly": is_anomaly,
            "statistical_anomaly": statistical_anomaly,
            "double_counting_detected": dc["double_counting_detected"],
            "double_counting_reason": dc["double_counting_reason"],
            "anomaly_score": score,
            "emission_difference": engineered["emission_difference"],
            "absolute_emission_difference": engineered["absolute_emission_difference"],
            "emission_difference_percentage": percentage,
            "model_used": model.filename,
            "model_type": model.estimator_type,
            "detection_status": status,
            "score_interpretation": "IsolationForest decision_function: higher = more normal",
            "detection_timestamp": datetime.now(timezone.utc).isoformat(),
            "inference_ms": round(elapsed_ms, 2),
        }