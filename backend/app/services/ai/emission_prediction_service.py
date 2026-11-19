"""Model 1 - Emission Prediction service.

Wraps the trained emission regressor exported by ``ai/training/train_models.py``
(``xgboost_emission_model.pkl`` / ``random_forest_emission_model.pkl``).

The artifact is a fitted ``Pipeline`` (`ColumnTransformer` + `XGBRegressor`), so
the caller supplies raw, human-readable fields exactly as in the notebook. The
pipeline performs the one-hot encoding of ``industry_type`` / ``organization_size``
/ ``location`` and the scaling of the numeric columns using the artifacts fitted
during training - nothing is re-fitted here.

Target learned during training: ``emissions`` in tCO2e. The notebook exposes no
prediction *period* concept, so no period is invented.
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

        prediction = float(raw[0])
        if prediction != prediction:  # NaN guard - never return a fake number
            raise model_loader.ModelLoadError("Emission model returned a non-numeric prediction.")

        logger.info("Emission prediction %.4f (%s, %.1f ms)", prediction, model.filename, elapsed_ms)
        return {
            "predicted_emissions": prediction,
            "unit": UNIT,
            "model_used": model.filename,
            "model_type": model.estimator_type,
            "prediction_timestamp": datetime.now(timezone.utc).isoformat(),
            "inference_ms": round(elapsed_ms, 2),
        }
