"""Model artifact loading, caching and integrity verification.

Why a dedicated loader
----------------------
The three trained models are ``sklearn.pipeline.Pipeline`` objects persisted with
``joblib`` by ``ai/training/train_models.py``. Loading them correctly requires
more than ``joblib.load``:

* the artifact must live in a path that does not depend on the process' current
  working directory,
* the bundled ``ColumnTransformer`` must actually expose the raw columns the
  notebook/training script used, otherwise inference silently receives the wrong
  feature order,
* a corrupt or truncated file must produce a clear diagnostic instead of an
  opaque ``pickle`` traceback,
* the artifact must be loaded once and cached - never re-read per request.

This module owns all of that. It never trains, re-fits or mutates a model.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import get_settings

logger = logging.getLogger("carbon.ml")


class ModelLoadError(RuntimeError):
    """Base class for every failure while locating/loading a model artifact."""


class ModelNotLoaded(ModelLoadError):
    """Raised when a required artifact is missing (kept for API compatibility).

    ``app.routes.emissions`` and any caller that predates the AI package still
    imports this name from ``ml_service``; the loader raises the same class so a
    missing file maps to a clean ``503 model_not_loaded`` response.
    """

    def __init__(self, filename: str, models_dir: Optional[Path] = None) -> None:
        self.filename = filename
        self.models_dir = str(models_dir) if models_dir else ""
        location = f" in {models_dir}" if models_dir else ""
        super().__init__(
            f"Model file '{filename}' was not found{location}. Export it from the "
            "training run (ai/training/train_models.py) and place it in the models "
            "directory (see app/ml_models/README.md)."
        )


class ModelCorruptError(ModelLoadError):
    """Raised when a file exists but cannot be deserialised."""


class ModelSchemaError(ModelLoadError):
    """Raised when a loaded artifact does not match the expected feature schema."""


@dataclass(frozen=True)
class ModelSpec:
    """Everything needed to locate and validate one trained artifact.

    ``candidates`` is ordered: the first file that exists is used. The training
    script deliberately writes the *winning* pipeline under both the ``random_
    forest_*`` and ``xgboost_*`` names, so either candidate may hold the same
    estimator.
    """

    key: str
    candidates: Tuple[str, ...]
    required_features: Tuple[str, ...]
    categorical_features: Tuple[str, ...] = ()
    kind: str = "regressor"  # "regressor" | "anomaly"


# ---------------------------------------------------------------------------
# The three trained models, as produced by ai/training/train_models.py
# ---------------------------------------------------------------------------
EMISSION_SPEC = ModelSpec(
    key="emission",
    candidates=("xgboost_emission_model.pkl", "random_forest_emission_model.pkl"),
    required_features=(
        "industry_type",
        "organization_size",
        "location",
        "year",
        "fuel_consumption",
        "electricity_usage",
        "renewable_energy_percentage",
        "production_volume",
        "fleet_size",
        "machine_hours",
        "historical_emissions",
    ),
    categorical_features=("industry_type", "organization_size", "location"),
    kind="regressor",
)

FRAUD_SPEC = ModelSpec(
    key="fraud",
    candidates=("isolation_forest_fraud.pkl", "fraud_isolation_forest.pkl"),
    required_features=(
        "predicted_emissions",
        "reported_emissions",
        "emission_difference",
        "absolute_emission_difference",
        "emission_difference_percentage",
        "carbon_credits_owned",
        "credits_bought",
        "credits_sold",
        "transaction_frequency",
        "credit_activity",
    ),
    categorical_features=(),
    kind="anomaly",
)

RISK_SPEC = ModelSpec(
    key="risk",
    candidates=("xgboost_risk_model.pkl", "random_forest_risk_model.pkl"),
    required_features=(
        "industry_type",
        "organization_size",
        "location",
        "emission_trend",
        "fuel_consumption",
        "electricity_usage",
        "renewable_energy_percentage",
        "predicted_emissions",
        "fraud_flag",
        "anomaly_score",
        "challenge_completion_rate",
        "behavior_score",
        "penalty_history",
        "carbon_credits_owned",
    ),
    categorical_features=("industry_type", "organization_size", "location", "emission_trend"),
    kind="regressor",
)

SPECS: Dict[str, ModelSpec] = {
    EMISSION_SPEC.key: EMISSION_SPEC,
    FRAUD_SPEC.key: FRAUD_SPEC,
    RISK_SPEC.key: RISK_SPEC,
}


@dataclass
class LoadedModel:
    """A verified artifact plus the metadata the API reports back."""

    spec: ModelSpec
    filename: str
    path: Path
    estimator: Any
    feature_names_in: List[str] = field(default_factory=list)

    @property
    def estimator_type(self) -> str:
        return type(self.estimator).__name__

    def describe(self) -> dict:
        return {
            "key": self.spec.key,
            "file": self.filename,
            "estimator": self.estimator_type,
            "features": list(self.feature_names_in),
        }


def _pipeline_estimator(artifact: Any) -> Any:
    """Return the final estimator of a Pipeline, or the artifact itself."""
    named_steps = getattr(artifact, "named_steps", None)
    if named_steps:
        return list(named_steps.values())[-1]
    return artifact


def _feature_names_in(artifact: Any) -> List[str]:
    """Best-effort recovery of the raw input column order from an artifact.

    Trained artifacts are Pipelines whose ``prep`` ``ColumnTransformer`` records
    ``feature_names_in_``. Some exports only carry the fitted selector on the
    transformer itself, so both places are checked.
    """
    for holder in (artifact, *getattr(artifact, "named_steps", {}).values()):
        names = getattr(holder, "feature_names_in_", None)
        if names is not None:
            return [str(n) for n in names]
    return []


class ModelLoader:
    """Loads, validates and caches the trained artifacts.

    Thread-safe: FastAPI serves sync endpoints from a worker thread pool, so two
    requests can race to load. A lock plus a per-key cache guarantees each file
    is deserialised exactly once per process.
    """

    def __init__(self, models_dir: Optional[Path] = None, max_mb: Optional[float] = None) -> None:
        settings = get_settings()
        self.models_dir: Path = models_dir or settings.models_path
        self.max_bytes: int = int((max_mb if max_mb is not None else settings.max_model_mb) * 1024 * 1024)
        self._cache: Dict[str, LoadedModel] = {}
        self._lock = threading.Lock()

    # -- discovery ---------------------------------------------------------
    def resolve_path(self, spec: ModelSpec) -> Path:
        for filename in spec.candidates:
            path = self.models_dir / filename
            if path.is_file():
                return path
        raise ModelNotLoaded(" or ".join(spec.candidates), self.models_dir)

    def status(self) -> List[dict]:
        """Report every configured model without raising (for /health/models)."""
        report = []
        for spec in SPECS.values():
            entry = {"key": spec.key, "candidates": list(spec.candidates)}
            try:
                loaded = self.get(spec.key)
            except ModelLoadError as exc:
                entry.update({"loaded": False, "error": type(exc).__name__, "detail": str(exc)})
            else:
                entry.update({"loaded": True, **loaded.describe()})
            report.append(entry)
        return report

    # -- loading -----------------------------------------------------------
    def get(self, key: str) -> LoadedModel:
        try:
            spec = SPECS[key]
        except KeyError as exc:  # programming error, not user input
            raise KeyError(f"Unknown model key '{key}'") from exc

        cached = self._cache.get(key)
        if cached is not None:
            return cached

        with self._lock:
            cached = self._cache.get(key)  # double-checked: another thread may have won
            if cached is not None:
                return cached
            loaded = self._load(spec)
            self._cache[key] = loaded
            logger.info(
                "Loaded %s model '%s' (%s, %d features) from %s",
                spec.key,
                loaded.filename,
                loaded.estimator_type,
                len(loaded.feature_names_in),
                loaded.path.name,
            )
            return loaded

    def _load(self, spec: ModelSpec) -> LoadedModel:
        path = self.resolve_path(spec)

        size = path.stat().st_size
        if size == 0:
            raise ModelCorruptError(f"Model file '{path.name}' is empty (0 bytes).")
        if size > self.max_bytes:
            raise ModelCorruptError(
                f"Model file '{path.name}' is {size / 1024 / 1024:.1f} MB which exceeds the "
                f"{self.max_bytes / 1024 / 1024:.0f} MB safety limit (raise ML_MAX_MODEL_MB)."
            )

        try:
            import joblib
        except ImportError as exc:  # dependency missing -> explicit, not silent
            raise ModelLoadError(
                "The 'joblib' package is required to load the trained models. "
                "Install the backend requirements (pip install -r requirements.txt)."
            ) from exc

        try:
            artifact = joblib.load(path)
        except Exception as exc:  # noqa: BLE001 - surfaced as a clear diagnostic
            raise ModelCorruptError(
                f"Model file '{path.name}' could not be deserialised: {type(exc).__name__}: {exc}"
            ) from exc

        estimator = _pipeline_estimator(artifact)
        if not hasattr(artifact, "predict"):
            raise ModelSchemaError(
                f"Model file '{path.name}' does not expose predict() "
                f"(loaded {type(artifact).__name__})."
            )

        if spec.kind == "anomaly" and not hasattr(artifact, "decision_function"):
            raise ModelSchemaError(
                f"Anomaly model '{path.name}' must provide decision_function()."
            )

        feature_names_in = _feature_names_in(artifact)
        if feature_names_in:
            missing = [f for f in spec.required_features if f not in feature_names_in]
            if missing:
                raise ModelSchemaError(
                    f"Model file '{path.name}' does not match its expected schema; "
                    f"missing input column(s): {', '.join(missing)}. "
                    "Re-export the artifact from ai/training/train_models.py."
                )
        else:
            # Older exports may not record names; fall back to the spec so the
            # caller still gets a deterministic order (the Pipeline itself still
            # selects columns by name).
            feature_names_in = list(spec.required_features)

        return LoadedModel(
            spec=spec,
            filename=path.name,
            path=path,
            estimator=artifact,
            feature_names_in=feature_names_in,
        )

    # -- maintenance -------------------------------------------------------
    def clear(self) -> None:
        """Drop the cache (tests, or after replacing an artifact on disk)."""
        with self._lock:
            self._cache.clear()


_loader: Optional[ModelLoader] = None
_loader_lock = threading.Lock()


def get_loader() -> ModelLoader:
    """Process-wide singleton loader."""
    global _loader
    if _loader is None:
        with _loader_lock:
            if _loader is None:
                _loader = ModelLoader()
    return _loader


def reset_loader() -> None:
    """Test hook: forget the cached singleton and every loaded artifact."""
    global _loader
    with _loader_lock:
        if _loader is not None:
            _loader.clear()
        _loader = None
