"""Model manager: one entry point for the three AI services plus lifecycle helpers.

Responsibilities
----------------
* Own the three service objects (emission, fraud, risk) so a route never builds a
  model itself.
* Warm the models during application startup without letting a missing artifact
  take the whole backend down - the rest of the app (auth, credits, reports) must
  keep working, and ``/health/models`` reports exactly what failed and why.
* Keep the models **independently callable**. The workflow helpers below chain
  them only where the *real* feature dependencies allow it (the fraud model needs
  a predicted emission; the risk model needs ``predicted_emissions``, ``fraud_flag``
  and ``anomaly_score``). Reward/penalty decisions stay in ``credit_service``.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from app.services.ai import model_loader
from app.services.ai.emission_prediction_service import EmissionPredictionService
from app.services.ai.fraud_detection_service import FraudDetectionService
from app.services.ai.risk_scoring_service import RiskScoringService

logger = logging.getLogger("carbon.ml.manager")


class ModelManager:
    """Holds the three services and exposes them to the API layer."""

    def __init__(self, loader: model_loader.ModelLoader | None = None) -> None:
        self.loader = loader or model_loader.get_loader()
        self.emission = EmissionPredictionService(self.loader)
        self.fraud = FraudDetectionService(self.loader)
        self.risk = RiskScoringService(self.loader)

    # -- lifecycle ---------------------------------------------------------
    def warm_up(self) -> Dict[str, Any]:
        """Load every model once, reporting per-model success/failure.

        Called from the app lifespan. A failure is logged loudly but never
        raised: a model problem must not stop the backend from serving auth and
        the rest of the product. ``/health/models`` surfaces the same detail.
        """
        report = self.loader.status()
        for entry in report:
            if entry["loaded"]:
                logger.info("Model '%s' ready (%s)", entry["key"], entry.get("file"))
            else:
                logger.error(
                    "Model '%s' NOT available: %s: %s",
                    entry["key"],
                    entry.get("error"),
                    entry.get("detail"),
                )
        return {entry["key"]: entry["loaded"] for entry in report}

    def status(self) -> List[dict]:
        return self.loader.status()

    # -- independent calls -------------------------------------------------
    def predict_emission(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.emission.predict(payload)

    def detect_fraud(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.fraud.check(payload)

    def score_risk(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.risk.score(payload)

    # -- composed workflow -------------------------------------------------
    def analyse_fraud_with_prediction(
        self, emission_payload: Dict[str, Any], fraud_payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Emission prediction -> fraud/anomaly check, in one call.

        The fraud model's first feature is ``predicted_emissions``; when the
        caller has not supplied one, the real emission model's output is used so
        the two models are chained exactly as designed. The caller's
        ``reported_emissions`` and credit fields are always respected.
        """
        emission = None
        predicted = fraud_payload.get("predicted_emissions")
        if predicted is None:
            if not emission_payload:
                raise ValueError(
                    "Provide either predicted_emissions, or full emission inputs so the "
                    "emission model can produce it."
                )
            emission = self.predict_emission(emission_payload)
            predicted = emission["predicted_emissions"]

        merged = dict(fraud_payload)
        merged["predicted_emissions"] = predicted
        fraud = self.detect_fraud(merged)
        return {"emission": emission, "predicted_emissions": predicted, "fraud": fraud}

    def score_risk_from_results(
        self,
        risk_payload: Dict[str, Any],
        fraud_result: Optional[Dict[str, Any]] = None,
        emission_result: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Fill a risk payload from real upstream model outputs.

        Only derived from *actual* model results - nothing is fabricated. Fields
        the caller already supplies take precedence.
        """
        payload = dict(risk_payload)
        if emission_result and "predicted_emissions" not in payload:
            payload["predicted_emissions"] = emission_result["predicted_emissions"]
        if fraud_result:
            payload.setdefault("fraud_flag", int(bool(fraud_result["is_anomaly"])))
            payload.setdefault("anomaly_score", float(fraud_result["anomaly_score"]))
        extra: Dict[str, Any] = {}
        if fraud_result:
            extra["fraud_anomaly_score"] = fraud_result["anomaly_score"]
        return self.risk.score(payload, extra=extra)


_manager: Optional[ModelManager] = None


def get_model_manager() -> ModelManager:
    """Process-wide singleton manager."""
    global _manager
    if _manager is None:
        _manager = ModelManager()
    return _manager


def reset_model_manager() -> None:
    """Test hook: drop the manager (and its cached models)."""
    global _manager
    _manager = None
