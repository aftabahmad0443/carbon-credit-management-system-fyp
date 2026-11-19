"""Shapes and helpers shared by the three AI services.

The trained artifacts are fitted ``sklearn`` Pipelines, so the services must feed
them a ``pandas.DataFrame`` whose columns are the *raw* training columns in the
notebook's order. These helpers centralise that contract so a caller can never
silently pass the wrong columns or the wrong order.
"""

from __future__ import annotations

from typing import Dict, List, Mapping, Sequence

import pandas as pd

from app.services.ai.model_loader import LoadedModel, ModelSchemaError


def build_row(model: LoadedModel, payload: Mapping[str, object], required: Sequence[str]) -> pd.DataFrame:
    """Build a single-row DataFrame in the exact feature order the model expects.

    Raises :class:`ModelSchemaError` (a ``ModelLoadError``) if a required feature
    is absent, so a malformed internal call surfaces as a clear diagnostic rather
    than a ``KeyError``.
    """
    missing = [name for name in required if name not in payload]
    if missing:
        raise ModelSchemaError(
            "Missing required feature(s) for the "
            f"{model.spec.key} model: {', '.join(missing)}."
        )
    return pd.DataFrame([{name: payload[name] for name in required}])


# ---------------------------------------------------------------------------
# Feature engineering mirrors the *training* code exactly.
#
# ai/training/train_models.py consumes a fraud table whose engineered columns
# were produced by ai/datasets/generate_datasets.py:
#     diff        = reported - predicted
#     abs_diff    = |diff|
#     pct         = |diff| / clip(predicted, 1e-6, None) * 100
#     activity    = bought + sold
# ---------------------------------------------------------------------------
def derive_fraud_features(payload: Mapping[str, float]) -> Dict[str, float]:
    predicted = float(payload["predicted_emissions"])
    reported = float(payload["reported_emissions"])
    difference = reported - predicted
    absolute = abs(difference)
    denominator = max(abs(predicted), 1e-6)  # identical to np.clip(predicted, 1e-6, None)
    percentage = absolute / denominator * 100
    return {
        "predicted_emissions": predicted,
        "reported_emissions": reported,
        "emission_difference": difference,
        "absolute_emission_difference": absolute,
        "emission_difference_percentage": percentage,
        "carbon_credits_owned": float(payload["carbon_credits_owned"]),
        "credits_bought": float(payload["credits_bought"]),
        "credits_sold": float(payload["credits_sold"]),
        "transaction_frequency": float(payload["transaction_frequency"]),
        "credit_activity": float(payload["credits_bought"]) + float(payload["credits_sold"]),
    }


def frame_from_features(features: Mapping[str, float], order: Sequence[str]) -> pd.DataFrame:
    """Single-row DataFrame with an explicit column order."""
    return pd.DataFrame([{name: features[name] for name in order}])


def clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


__all__: List[str] = [
    "build_row",
    "derive_fraud_features",
    "frame_from_features",
    "clip",
]
