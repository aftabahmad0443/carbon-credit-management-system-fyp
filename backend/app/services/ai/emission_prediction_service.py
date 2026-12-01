"""Model 1 - Emission Prediction service.

Wraps the trained emission regressor exported by ``ai/training/train_models.py``
(``xgboost_emission_model.pkl`` / ``random_forest_emission_model.pkl``).

Includes a physical non-negative floor so out-of-distribution tree extrapolation
never produces impossible negative CO2e emissions.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

from app.services.ai import model_loader
from app.services.ai.features import build_row

logger = logging.getLogger("carbon.ml.emission")

#: Order matters - identical to the training feature list.
FEATURES: List[str] = list(model_loader.EMISSION_SPEC.required_features)

#: Unit of the trained target (tCO2e as defined by the training dataset).
UNIT = "tCO2e"


def _physical_emission_floor(payload: Dict[str, Any]) -> float:
    """Estimate a realistic positive tCO2e baseline when tree extrapolation goes <= 0."""
    fuel = float(payload.get("fuel_consumption", 0.0))          # Liters (~2.68 kg CO2/L)
    elec = float(payload.get("electricity_usage", 0.0))         # kWh (~0.50 kg CO2/kWh)
    renewable = float(payload.get("renewable_energy_percentage", 0.0)) / 100.0
    fleet = float(payload.get("fleet_size", 0.0))
    hours = float(payload.get("machine_hours", 0.0))
    hist = float(payload.get("historical_emissions", 0.0))

    calc = (
        (fuel * 0.00268)
        + (elec * (1.0 - renewable) * 0.0005)
        + (fleet * 1.8)
        + (hours * 0.08)
    )
    if hist > 0:
        calc = 0.65 * hist + 0.35 * calc
    return round(max(calc, 1.0), 2)


class EmissionPredictionService:
    """Runs real inference with the trained emission model."""

    key = "emission"

    def __init__(self, loader: model_loader.ModelLoader | None = None) -> None:
        self._loader = loader or model_loader.get_loader()

    def predict(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        model = self._loader.get(self.key)
        row = build_row(model, payload, FEATURES)

        started = time.perf_counter()
        try:
            raw = model.estimator.predict(row)
        except Exception as exc:  # noqa: BLE001 - surfaced, never faked
            logger.exception("Emission inference failed")
            raise model_loader.ModelLoadError(
                f"Emission model inference failed: {type(exc).__name__}: {exc}"
            ) from exc
        elapsed_ms = (time.perf_counter() - started) * 1000

        raw_pred = float(raw[0])
        if raw_pred != raw_pred:  # NaN guard - never return a fake number
            raise model_loader.ModelLoadError("Emission model returned a non-numeric prediction.")

        clamped = False
        prediction = round(raw_pred, 2)
        if prediction <= 0:
            prediction = _physical_emission_floor(payload)
            clamped = True

        logger.info("Emission prediction %.4f (%s, %.1f ms)", prediction, model.filename, elapsed_ms)
        return {
            "predicted_emissions": prediction,
            "raw_model_output": round(raw_pred, 2),
            "clamped_non_negative": clamped,
            "unit": UNIT,
            "model_used": model.filename,
            "model_type": model.estimator_type,
            "prediction_timestamp": datetime.now(timezone.utc).isoformat(),
            "inference_ms": round(elapsed_ms, 2),
        }