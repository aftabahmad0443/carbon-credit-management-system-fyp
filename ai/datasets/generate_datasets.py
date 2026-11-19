"""Deterministic synthetic dataset generator for the FYP AI models.

The repository did not ship the Kaggle datasets (only notebook code was shared).
To keep the whole pipeline reproducible and demoable offline, this script
generates statistically plausible datasets with the exact columns the three
models were designed around (see ``backend/app/schemas/emission_schema.py``).

It is a *prototype* dataset generator, not a substitute for the real Kaggle
data: replace the CSVs in this folder with the real ones and re-run
``ai/training/train_models.py`` — the schemas match.

Usage:
    python ai/datasets/generate_datasets.py
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
OUT = Path(__file__).resolve().parent

INDUSTRIES = ["manufacturing", "agriculture", "logistics", "energy", "textiles", "food_processing"]
SIZES = ["small", "medium", "large"]
LOCATIONS = ["Punjab", "Sindh", "KPK", "Balochistan", "Islamabad"]
TRENDS = ["decreasing", "stable", "increasing"]


def _rng() -> np.random.Generator:
    return np.random.default_rng(SEED)


def emission_dataset(n: int = 4000) -> pd.DataFrame:
    """Tabular emission dataset with a deterministic physical relationship.

    Target: ``emissions`` (tCO2e) derived from fuel, electricity, renewable
    share, production, fleet and machine hours plus multiplicative noise.
    """
    rng = _rng()
    industry = rng.choice(INDUSTRIES, n)
    size = rng.choice(SIZES, n)
    location = rng.choice(LOCATIONS, n)
    year = rng.integers(2018, 2027, n)

    size_scale = np.select([size == "small", size == "medium", size == "large"], [0.6, 1.0, 1.7])
    industry_scale = np.select(
        [industry == "manufacturing", industry == "agriculture", industry == "logistics",
         industry == "energy", industry == "textiles", industry == "food_processing"],
        [1.3, 0.8, 1.1, 1.6, 1.0, 0.9],
    )

    fuel = rng.gamma(2.0, 500.0, n) * size_scale
    electricity = rng.gamma(2.5, 3000.0, n) * size_scale
    renewable = np.clip(rng.normal(22, 14, n), 0, 100)
    production = rng.gamma(3.0, 1500.0, n) * size_scale
    fleet = np.clip(rng.poisson(10, n) * size_scale, 1, None)
    machine_hours = rng.gamma(3.0, 150.0, n) * size_scale

    base = (
        fuel * 2.68 * industry_scale          # diesel/gas combustion factor
        + electricity * 0.42 * industry_scale  # grid emission factor
        + production * 0.05
        + fleet * 12.0
        + machine_hours * 0.35
    )
    renewable_factor = 1.0 - (renewable / 100.0) * 0.55
    noise = rng.normal(1.0, 0.07, n)
    emissions = np.clip(base * renewable_factor * noise, 1.0, None)

    historical = emissions * rng.normal(1.05, 0.10, n)

    return pd.DataFrame({
        "industry_type": industry,
        "organization_size": size,
        "location": location,
        "year": year,
        "fuel_consumption": np.round(fuel, 2),
        "electricity_usage": np.round(electricity, 2),
        "renewable_energy_percentage": np.round(renewable, 2),
        "production_volume": np.round(production, 2),
        "fleet_size": fleet.astype(float),
        "machine_hours": np.round(machine_hours, 2),
        "historical_emissions": np.round(historical, 2),
        "emissions": np.round(emissions, 2),
    })


def fraud_dataset(n: int = 4000, anomaly_rate: float = 0.06) -> pd.DataFrame:
    """Anomaly dataset. There are NO ground-truth fraud labels in the source
    notebooks, so this stays an *unsupervised* anomaly-detection problem:
    Isolation Forest is trained on the normal population and the injected
    outliers only exist to let us *evaluate* detection, never as a label column
    the model is trained on.
    """
    rng = _rng()
    predicted = rng.gamma(3.0, 300.0, n)
    reported = predicted * rng.normal(1.0, 0.06, n)

    n_anom = int(n * anomaly_rate)
    idx = rng.choice(n, n_anom, replace=False)
    # Injected anomalies: under-reported emissions + bursty credit activity.
    reported[idx] = predicted[idx] * rng.uniform(0.15, 0.5, n_anom)

    credits_owned = rng.gamma(2.0, 40.0, n)
    bought = rng.poisson(4, n).astype(float)
    sold = rng.poisson(2, n).astype(float)
    bought[idx] = rng.integers(40, 120, n_anom).astype(float)
    sold[idx] = rng.integers(30, 100, n_anom).astype(float)
    frequency = rng.poisson(5, n).astype(float)
    frequency[idx] = rng.integers(30, 80, n_anom).astype(float)

    diff = reported - predicted
    return pd.DataFrame({
        "predicted_emissions": np.round(predicted, 2),
        "reported_emissions": np.round(reported, 2),
        "emission_difference": np.round(diff, 2),
        "absolute_emission_difference": np.round(np.abs(diff), 2),
        "emission_difference_percentage": np.round(np.abs(diff) / np.clip(predicted, 1e-6, None) * 100, 2),
        "carbon_credits_owned": np.round(credits_owned, 2),
        "credits_bought": bought,
        "credits_sold": sold,
        "transaction_frequency": frequency,
        "credit_activity": bought + sold,
        "_injected_anomaly": 0,
    }).assign(_injected_anomaly=lambda d: d.index.isin(idx).astype(int))


def risk_dataset(n: int = 4000) -> pd.DataFrame:
    """Risk-score dataset (0-100) with the proposal's band semantics baked in:
    low score = good behaviour (Excellent), high score = Critical."""
    rng = _rng()
    industry = rng.choice(INDUSTRIES, n)
    size = rng.choice(SIZES, n)
    location = rng.choice(LOCATIONS, n)
    trend = rng.choice(TRENDS, n)

    size_scale = np.select([size == "small", size == "medium", size == "large"], [0.6, 1.0, 1.7])
    fuel = rng.gamma(2.0, 500.0, n) * size_scale
    electricity = rng.gamma(2.5, 3000.0, n) * size_scale
    renewable = np.clip(rng.normal(25, 15, n), 0, 100)
    predicted = (fuel * 2.0 + electricity * 0.4) * (1 - renewable / 250.0)
    fraud_flag = rng.binomial(1, 0.08, n)
    anomaly_score = rng.normal(0.1, 0.08, n) - fraud_flag * 0.25
    challenge_rate = np.clip(rng.normal(55, 25, n), 0, 100)
    behavior = np.clip(rng.normal(60, 20, n), 0, 100)
    penalty_history = rng.poisson(0.5, n).astype(float)
    credits = rng.gamma(2.0, 40.0, n)

    # Higher risk => more emissions, worse behaviour, less renewables, more fraud.
    norm_emissions = (predicted - predicted.mean()) / (predicted.std() + 1e-6)
    score = (
        45
        + 14 * norm_emissions
        - 0.30 * renewable
        - 0.22 * behavior
        - 0.12 * challenge_rate
        + 18 * fraud_flag
        + 6 * penalty_history
        + np.select([trend == "increasing", trend == "stable", trend == "decreasing"], [10, 0, -10])
        + rng.normal(0, 5, n)
    )
    score = np.clip(score, 0, 100)

    return pd.DataFrame({
        "industry_type": industry,
        "organization_size": size,
        "location": location,
        "emission_trend": trend,
        "fuel_consumption": np.round(fuel, 2),
        "electricity_usage": np.round(electricity, 2),
        "renewable_energy_percentage": np.round(renewable, 2),
        "predicted_emissions": np.round(predicted, 2),
        "fraud_flag": fraud_flag,
        "anomaly_score": np.round(anomaly_score, 4),
        "challenge_completion_rate": np.round(challenge_rate, 2),
        "behavior_score": np.round(behavior, 2),
        "penalty_history": penalty_history,
        "carbon_credits_owned": np.round(credits, 2),
        "risk_score": np.round(score, 2),
    })


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, df in (
        ("emission_dataset.csv", emission_dataset()),
        ("fraud_dataset.csv", fraud_dataset()),
        ("risk_dataset.csv", risk_dataset()),
    ):
        path = OUT / name
        df.to_csv(path, index=False)
        print(f"wrote {path}  rows={len(df)} cols={len(df.columns)}")


if __name__ == "__main__":
    main()