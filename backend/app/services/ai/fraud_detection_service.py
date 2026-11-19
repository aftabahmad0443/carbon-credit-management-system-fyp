"""Model 2 - Fraud / Anomaly Detection service.

The exported artifact (``isolation_forest_fraud.pkl``) is a fitted Pipeline
(`ColumnTransformer` scaler + ``IsolationForest``). It is **unsupervised**: the
training code trains only on the normal population, so its output is an *anomaly*
signal, never a supervised fraud probability.

Output semantics of ``IsolationForest`` (scikit-learn):
  * ``predict``          -> ``-1`` = outlier, ``+1`` = inlier
  * ``decision_function``-> higher = more normal, lower = more anomalous

The API therefore reports an *anomaly* flag and the raw decision score. It does
not label anything "fraud"; a flagged record means "statistically unusual and
worth review".
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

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


class FraudDetectionService:
    """Runs real anomaly inference with the trained Isolation Forest."""

    key = "fraud"

    def __init__(self, loader: model_loader.ModelLoader | None = None) -> None:
        self._loader = loader or model_loader.get_loader()

    def check(self, payload: Dict[str, Any]) -> Dict[str, Any]:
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

        is_anomaly = prediction == -1
        percentage = engineered["emission_difference_percentage"]
        logger.info(
            "Fraud check anomaly=%s score=%.5f (%.1f ms)", is_anomaly, score, elapsed_ms
        )

        return {
            # Real, model-derived fields (frontend already renders these three).
            "is_anomaly": is_anomaly,
            "anomaly_score": score,
            "emission_difference": engineered["emission_difference"],
            "absolute_emission_difference": engineered["absolute_emission_difference"],
            "emission_difference_percentage": percentage,
            "model_used": model.filename,
            "model_type": model.estimator_type,
            # Clear semantics for the client: this is an anomaly signal, not a
            # supervised fraud verdict. Higher score = more normal.
            "detection_status": "anomaly_detected" if is_anomaly else "normal",
            "score_interpretation": "IsolationForest decision_function: higher = more normal",
            "detection_timestamp": datetime.now(timezone.utc).isoformat(),
            "inference_ms": round(elapsed_ms, 2),
        }
