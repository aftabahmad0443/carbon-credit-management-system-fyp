"""Train and evaluate the three FYP models, then export artifacts.

Pipeline (training is separated from inference — the backend only *loads*):

    ai/datasets/*.csv  ->  preprocessing + training  ->  evaluation
                       ->  backend/app/ml_models/*.pkl (+ metrics.json)

Models:
    1. Emission estimation   : RandomForestRegressor  vs XGBRegressor  (best wins)
    2. Fraud / anomaly       : IsolationForest (unsupervised — no fraud labels exist)
    3. Emission risk scoring : XGBRegressor vs RandomForestRegressor  (best wins)

Usage:
    python ai/training/train_models.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ROOT / "ai" / "datasets"
MODELS = ROOT / "backend" / "app" / "ml_models"
MODELS.mkdir(parents=True, exist_ok=True)

EMISSION_FEATURES = [
    "industry_type", "organization_size", "location", "year", "fuel_consumption",
    "electricity_usage", "renewable_energy_percentage", "production_volume",
    "fleet_size", "machine_hours", "historical_emissions",
]
CATEGORICAL = ["industry_type", "organization_size", "location", "emission_trend"]

FRAUD_FEATURES = [
    "predicted_emissions", "reported_emissions", "emission_difference",
    "absolute_emission_difference", "emission_difference_percentage",
    "carbon_credits_owned", "credits_bought", "credits_sold",
    "transaction_frequency", "credit_activity",
]

RISK_FEATURES = [
    "industry_type", "organization_size", "location", "emission_trend",
    "fuel_consumption", "electricity_usage", "renewable_energy_percentage",
    "predicted_emissions", "fraud_flag", "anomaly_score",
    "challenge_completion_rate", "behavior_score", "penalty_history",
    "carbon_credits_owned",
]


def _preprocessor(features: list[str]) -> ColumnTransformer:
    # Select by column NAME (DataFrame input) so the pipeline is fed the same
    # shape at training and at backend inference time. The categorical branch is
    # omitted entirely when a model has no categorical features (e.g. fraud):
    # an empty ColumnTransformer selector makes sklearn apply the numeric
    # scaler to every column, including object dtype ones, and it crashes.
    cats = [c for c in features if c in CATEGORICAL]
    nums = [c for c in features if c not in CATEGORICAL]
    transformers = []
    if cats:
        transformers.append(("cat", OneHotEncoder(handle_unknown="ignore"), cats))
    transformers.append(("num", StandardScaler(), nums))
    return ColumnTransformer(transformers)


def _require(name: str) -> pd.DataFrame:
    path = DATASETS / name
    if not path.exists():
        sys.exit(f"Missing dataset {path}. Run: python ai/datasets/generate_datasets.py")
    return pd.read_csv(path)


def train_emission() -> dict:
    df = _require("emission_dataset.csv")
    X, y = df[EMISSION_FEATURES], df["emissions"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42)

    candidates = {
        "random_forest_emission_model.pkl": RandomForestRegressor(
            n_estimators=300, max_depth=18, min_samples_leaf=2, n_jobs=-1, random_state=42
        ),
    }
    try:
        from xgboost import XGBRegressor
        candidates["xgboost_emission_model.pkl"] = XGBRegressor(
            n_estimators=400, max_depth=6, learning_rate=0.06, subsample=0.9,
            colsample_bytree=0.9, random_state=42,
        )
    except ImportError:
        print("xgboost not installed — training Random Forest only")

    metrics: dict = {}
    best_name, best_score, best_pipe = None, float("inf"), None
    for filename, estimator in candidates.items():
        pipe = Pipeline([("prep", _preprocessor(EMISSION_FEATURES)), ("model", estimator)])
        pipe.fit(X_tr, y_tr)
        pred = pipe.predict(X_te)
        m = {
            "mae": float(mean_absolute_error(y_te, pred)),
            "rmse": float(root_mean_squared_error(y_te, pred)),
            "r2": float(r2_score(y_te, pred)),
        }
        metrics[filename] = m
        print(f"[emission] {filename}: MAE={m['mae']:.2f} RMSE={m['rmse']:.2f} R2={m['r2']:.4f}")
        if m["rmse"] < best_score:
            best_name, best_score, best_pipe = filename, m["rmse"], pipe

    # The backend tries random_forest first, then xgboost. Save the winner under
    # BOTH names it probes so inference always loads the best model.
    joblib.dump(best_pipe, MODELS / best_name)
    for filename in candidates:
        if filename != best_name:
            joblib.dump(best_pipe, MODELS / filename)
    print(f"[emission] selected {best_name} (lowest RMSE)")
    return {"selected": best_name, "candidates": metrics}


def train_fraud() -> dict:
    df = _require("fraud_dataset.csv")
    injected = df["_injected_anomaly"].to_numpy()
    X = df[FRAUD_FEATURES]

    # Unsupervised: fit only on the normal population so injected anomalies are
    # a genuine held-out evaluation signal, not training labels.
    X_normal = X[injected == 0]
    X_tr, _ = train_test_split(X_normal, test_size=0.2, random_state=42)

    pipe = Pipeline([
        ("prep", _preprocessor(FRAUD_FEATURES)),
        ("model", IsolationForest(n_estimators=300, contamination=0.05, random_state=42)),
    ])
    pipe.fit(X_tr)

    flagged = pipe.predict(X) == -1
    tp = int(((flagged == 1) & (injected == 1)).sum())
    fp = int(((flagged == 1) & (injected == 0)).sum())
    fn = int(((flagged == 0) & (injected == 1)).sum())
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    metrics = {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(2 * precision * recall / (precision + recall), 4) if (precision + recall) else 0.0,
        "flagged": int(flagged.sum()),
        "injected_anomalies": int(injected.sum()),
    }
    print(f"[fraud] precision={metrics['precision']} recall={metrics['recall']} f1={metrics['f1']}")

    joblib.dump(pipe, MODELS / "isolation_forest_fraud.pkl")
    joblib.dump(pipe, MODELS / "fraud_isolation_forest.pkl")
    return {"selected": "isolation_forest_fraud.pkl", "evaluation_on_injected_outliers": metrics}


def train_risk() -> dict:
    df = _require("risk_dataset.csv")
    X, y = df[RISK_FEATURES], df["risk_score"]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42)

    candidates = {
        "random_forest_risk_model.pkl": RandomForestRegressor(
            n_estimators=300, max_depth=16, min_samples_leaf=2, n_jobs=-1, random_state=42
        ),
    }
    try:
        from xgboost import XGBRegressor
        candidates["xgboost_risk_model.pkl"] = XGBRegressor(
            n_estimators=400, max_depth=6, learning_rate=0.06, subsample=0.9,
            colsample_bytree=0.9, random_state=42,
        )
    except ImportError:
        print("xgboost not installed — training Random Forest only")

    metrics: dict = {}
    best_name, best_score, best_pipe = None, float("inf"), None
    for filename, estimator in candidates.items():
        pipe = Pipeline([("prep", _preprocessor(RISK_FEATURES)), ("model", estimator)])
        pipe.fit(X_tr, y_tr)
        pred = np.clip(pipe.predict(X_te), 0, 100)
        m = {
            "mae": float(mean_absolute_error(y_te, pred)),
            "rmse": float(root_mean_squared_error(y_te, pred)),
            "r2": float(r2_score(y_te, pred)),
        }
        metrics[filename] = m
        print(f"[risk] {filename}: MAE={m['mae']:.2f} RMSE={m['rmse']:.2f} R2={m['r2']:.4f}")
        if m["rmse"] < best_score:
            best_name, best_score, best_pipe = filename, m["rmse"], pipe

    joblib.dump(best_pipe, MODELS / best_name)
    for filename in candidates:
        if filename != best_name:
            joblib.dump(best_pipe, MODELS / filename)
    print(f"[risk] selected {best_name} (lowest RMSE)")
    return {"selected": best_name, "candidates": metrics}


def main() -> None:
    report = {
        "emission": train_emission(),
        "fraud": train_fraud(),
        "risk": train_risk(),
    }
    (MODELS / "metrics.json").write_text(json.dumps(report, indent=2))
    print(f"\nArtifacts written to {MODELS}")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()