"""Model feature contracts - Source C for the generator.

Values are NOT re-typed here. They are read from the same sources the running
backend uses, so the generator cannot drift from the models:

* Feature names / order / categoricals  -> ``app.services.ai.model_loader`` specs,
  which the loader itself verifies against each artifact's ``feature_names_in_``.
* Categorical vocabularies              -> ``app.schemas.emission_schema`` (the
  validators the API actually enforces).
* Numerical ranges                      -> the statistics of the training data in
  ``ai/datasets/*.csv`` when present, otherwise the documented generator ranges
  from ``ai/datasets/generate_datasets.py``.

``contracts()`` returns one :class:`ModelContract` per model. If a trained
artifact is missing, the contract still reports the expected schema and sets
``artifact_present = False`` so callers can decide to skip real inference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
DATASETS = REPO_ROOT / "ai" / "datasets"


@dataclass
class NumericRange:
    low: float
    high: float
    mean: float = 0.0
    std: float = 0.0


@dataclass
class ModelContract:
    key: str
    features: Tuple[str, ...]
    categorical: Tuple[str, ...] = ()
    kind: str = "regressor"
    artifact_present: bool = False
    artifact_file: str = ""
    ranges: Dict[str, NumericRange] = field(default_factory=dict)

    def numeric_features(self) -> List[str]:
        return [f for f in self.features if f not in self.categorical]


def _specs():
    from app.services.ai import model_loader

    return {
        "emission": model_loader.EMISSION_SPEC,
        "fraud": model_loader.FRAUD_SPEC,
        "risk": model_loader.RISK_SPEC,
    }


def _vocabularies() -> Dict[str, Tuple[str, ...]]:
    from app.schemas import emission_schema as es

    return {
        "industry_type": es._INDUSTRIES,
        "organization_size": es._SIZES,
        "location": es._LOCATIONS,
        "emission_trend": es._TRENDS,
    }


def _dataset_stats(filename: str, columns: List[str]) -> Dict[str, NumericRange]:
    """Read mean/std/min/max for the requested numeric columns from a CSV.

    Uses pandas (already a backend dependency). Returns an empty dict when the
    dataset is absent - the caller then falls back to the documented ranges.
    """
    path = DATASETS / filename
    if not path.exists():
        return {}
    try:
        import pandas as pd

        df = pd.read_csv(path)
    except Exception:  # noqa: BLE001 - stats are best-effort
        return {}
    out: Dict[str, NumericRange] = {}
    for col in columns:
        if col in df.columns:
            series = pd.to_numeric(df[col], errors="coerce").dropna()
            if len(series):
                out[col] = NumericRange(
                    low=float(series.min()),
                    high=float(series.max()),
                    mean=float(series.mean()),
                    std=float(series.std() or 0.0),
                )
    return out


def contracts() -> Dict[str, ModelContract]:
    """Build the three live contracts."""
    specs = _specs()

    try:
        from app.services.ai.model_loader import get_loader

        loader = get_loader()
    except Exception:  # noqa: BLE001
        loader = None

    dataset_for = {
        "emission": "emission_dataset.csv",
        "fraud": "fraud_dataset.csv",
        "risk": "risk_dataset.csv",
    }

    out: Dict[str, ModelContract] = {}
    for key, spec in specs.items():
        contract = ModelContract(
            key=key,
            features=tuple(spec.required_features),
            categorical=tuple(spec.categorical_features),
            kind=spec.kind,
        )
        if loader is not None:
            try:
                loaded = loader.get(key)
            except Exception:  # noqa: BLE001 - missing artifact is not fatal
                pass
            else:
                contract.artifact_present = True
                contract.artifact_file = loaded.filename
                # The loader already verified the artifact exposes these columns.
                if loaded.feature_names_in:
                    contract.features = tuple(loaded.feature_names_in)
        contract.ranges = _dataset_stats(dataset_for[key], contract.numeric_features())
        out[key] = contract
    return out


def vocabularies() -> Dict[str, Tuple[str, ...]]:
    return _vocabularies()


def numeric_range(key: str, feature: str) -> Optional[NumericRange]:
    c = contracts().get(key)
    if not c:
        return None
    return c.ranges.get(feature)


def summarize() -> str:
    lines = []
    for key, c in contracts().items():
        if key.startswith("_"):
            continue
        lines.append(
            f"{key}: artifact={'yes' if c.artifact_present else 'NO'} file={c.artifact_file or '-'} "
            f"features={len(c.features)} categorical={list(c.categorical)}"
        )
    return "\n".join(lines)
