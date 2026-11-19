"""Scenario profiles - Phase 5 of the seed engine.

Each profile produces *model-compatible* payloads, i.e. dictionaries whose keys
are exactly the features the corresponding trained model expects
(``contracts.ModelContract.features``). Values are drawn from the training-data
statistics when available, so nothing is invented and no unit is guessed.

Scenarios
---------
normal          steady, internally consistent activity
improving       emissions trending down over the chronology (with noise, not
                forced monotonicity)
increasing      emissions trending up, worsening efficiency
anomalous       unusual combinations: large reported-vs-predicted gap, bursty
                credit activity, high transaction frequency. NOT labelled fraud.
unusual_valid   valid values at the edges of the documented domain
incomplete      some optional fields omitted (never a required model feature)

Everything here is deterministic given a seeded ``numpy`` Generator, so the same
run seed reproduces the same dataset.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np

from scripts.seed.contracts import ModelContract, NumericRange, vocabularies

# Documented fallbacks (ai/datasets/generate_datasets.py) used only when the
# training CSV is unavailable, so a payload is still plausible.
FALLBACK_RANGES: Dict[str, NumericRange] = {
    "year": NumericRange(2018, 2026, 2022, 2),
    "fuel_consumption": NumericRange(0, 8000, 1080, 700),
    "electricity_usage": NumericRange(0, 55000, 8300, 6000),
    "renewable_energy_percentage": NumericRange(0, 100, 23, 14),
    "production_volume": NumericRange(0, 26000, 4800, 4000),
    "fleet_size": NumericRange(1, 40, 10, 6),
    "machine_hours": NumericRange(0, 2000, 450, 380),
    "historical_emissions": NumericRange(1, 40000, 5000, 4500),
    "predicted_emissions": NumericRange(1, 30000, 3000, 3000),
    "reported_emissions": NumericRange(1, 30000, 3000, 3000),
    "carbon_credits_owned": NumericRange(0, 400, 80, 80),
    "credits_bought": NumericRange(0, 30, 4, 4),
    "credits_sold": NumericRange(0, 20, 2, 3),
    "transaction_frequency": NumericRange(0, 20, 5, 4),
    "anomaly_score": NumericRange(-0.4, 0.4, 0.1, 0.08),
    "challenge_completion_rate": NumericRange(0, 100, 55, 25),
    "behavior_score": NumericRange(0, 100, 60, 20),
    "penalty_history": NumericRange(0, 5, 0.5, 0.8),
}


def _range(contract: ModelContract, feature: str) -> NumericRange:
    r = contract.ranges.get(feature)
    if r and r.std > 0:
        return r
    return FALLBACK_RANGES.get(feature, NumericRange(0, 1, 0.5, 0.3))


@dataclass
class OrgProfile:
    """A single demo organization's stable identity."""

    index: int
    industry_type: str
    organization_size: str
    location: str
    base_renewable: float = 20.0

    def as_dict(self) -> dict:
        return {
            "industry_type": self.industry_type,
            "organization_size": self.organization_size,
            "location": self.location,
        }


def build_org_profiles(cfg) -> List[OrgProfile]:
    """Turn the config's organization_profiles into validated OrgProfiles.

    Every categorical is validated against the live API vocabulary; a bad value
    is a hard error so no invalid record is ever generated as "normal" data.
    """
    vocab = vocabularies()
    profiles_cfg = cfg.organization_profiles
    if not profiles_cfg:
        # Fall back to the first organization of each industry in the vocabulary.
        profiles_cfg = [
            {"industry_type": ind, "organization_size": "medium", "location": vocab["location"][0]}
            for ind in vocab["industry_type"]
        ]

    out: List[OrgProfile] = []
    for i in range(cfg.users):
        raw = profiles_cfg[i % len(profiles_cfg)]
        industry = str(raw.get("industry_type", "manufacturing")).lower()
        size = str(raw.get("organization_size", "medium")).lower()
        location = str(raw.get("location", "punjab")).lower()
        if industry not in vocab["industry_type"]:
            raise ValueError(f"organization_profiles[{i}].industry_type '{industry}' is not a valid industry")
        if size not in vocab["organization_size"]:
            raise ValueError(f"organization_profiles[{i}].organization_size '{size}' is not valid")
        if location not in vocab["location"]:
            raise ValueError(f"organization_profiles[{i}].location '{location}' is not valid")
        out.append(
            OrgProfile(
                index=i,
                industry_type=industry,
                organization_size=size,
                location=location,
                base_renewable=float(raw.get("base_renewable", 20.0)),
            )
        )
    return out


def scenario_for_user(cfg, rng: np.random.Generator) -> str:
    """Pick a scenario using the configured weights (deterministic in rng)."""
    weights = cfg.normalized_scenarios()
    keys = list(weights.keys())
    probs = np.array([weights[k] for k in keys], dtype=float)
    probs = probs / probs.sum()
    return str(rng.choice(keys, p=probs))


# ---------------------------------------------------------------------------
# Feature payload builders (model-aware)
# ---------------------------------------------------------------------------
def _draw(base: NumericRange, rng: np.random.Generator, variation: float, scale: float = 1.0) -> float:
    """Draw a plausible value around the training mean, within documented limits."""
    if base.std <= 0:
        return round(base.mean * scale, 2)
    value = rng.normal(base.mean * scale, base.std * variation)
    return round(float(np.clip(value, base.low, base.high)), 2)


def emission_payload(
    contract: ModelContract,
    org: OrgProfile,
    rng: np.random.Generator,
    *,
    variation: float,
    year: int,
    trend: str = "stable",
) -> Dict[str, object]:
    """Build a valid Model-1 (emission) input payload.

    The categoricals come from the organization; the numerics from the training
    distribution, adjusted by ``trend`` and by the organization's series so a
    user's records are internally consistent (an improving org genuinely uses
    less fuel/electricity over time).
    """
    size_scale = {"small": 0.6, "medium": 1.0, "large": 1.7}.get(org.organization_size, 1.0)
    trend_scale = {"decreasing": 0.85, "stable": 1.0, "increasing": 1.18}.get(trend, 1.0)
    renewable = org.base_renewable + (6.0 if trend == "decreasing" else -4.0 if trend == "increasing" else 0.0)

    payload: Dict[str, object] = {
        "industry_type": org.industry_type,
        "organization_size": org.organization_size,
        "location": org.location,
        "year": int(np.clip(year, int(_range(contract, "year").low), int(_range(contract, "year").high))),
        "fuel_consumption": _draw(_range(contract, "fuel_consumption"), rng, variation, size_scale * trend_scale),
        "electricity_usage": _draw(_range(contract, "electricity_usage"), rng, variation, size_scale * trend_scale),
        "renewable_energy_percentage": round(float(np.clip(renewable + rng.normal(0, 3 * variation), 0, 100)), 2),
        "production_volume": _draw(_range(contract, "production_volume"), rng, variation, size_scale),
        "fleet_size": _draw(_range(contract, "fleet_size"), rng, variation, size_scale),
        "machine_hours": _draw(_range(contract, "machine_hours"), rng, variation, size_scale * trend_scale),
        "historical_emissions": _draw(_range(contract, "historical_emissions"), rng, variation, size_scale),
    }
    # Keep only the features this model actually expects (schema adaptability).
    return {f: payload[f] for f in contract.features if f in payload}


def fraud_payload(
    predicted: float,
    rng: np.random.Generator,
    *,
    scenario: str,
    credits_owned: float,
    variation: float = 1.0,
) -> Dict[str, object]:
    """Build a Model-2 (fraud/anomaly) input payload from a real prediction.

    ``predicted_emissions`` must be a *real* Model-1 output (or an explicit
    caller value). The reported value is derived from the scenario:
      * normal/improving/increasing -> close to the prediction
      * anomalous                   -> a large under-report, plus bursty credits
    """
    if scenario == "anomalous":
        ratio = float(rng.uniform(0.15, 0.5))          # heavy under-reporting
        frequency = float(rng.integers(30, 80))
        bought = float(rng.integers(40, 120))
        sold = float(rng.integers(30, 100))
    else:
        ratio = float(rng.normal(1.0, 0.06))
        frequency = float(rng.poisson(5))
        bought = float(rng.poisson(4))
        sold = float(rng.poisson(2))

    return {
        "predicted_emissions": round(float(predicted), 2),
        "reported_emissions": round(float(max(predicted * ratio, 0.0)), 2),
        "carbon_credits_owned": round(float(max(credits_owned, 0.0)), 2),
        "credits_bought": bought,
        "credits_sold": sold,
        "transaction_frequency": frequency,
    }


def risk_payload(
    contract: ModelContract,
    org: OrgProfile,
    rng: np.random.Generator,
    *,
    variation: float,
    predicted_emissions: float,
    fraud_flag: int,
    anomaly_score: float,
    challenge_completion_rate: Optional[float] = None,
    behavior_score: Optional[float] = None,
    penalty_history: Optional[float] = None,
    carbon_credits_owned: float = 0.0,
) -> Dict[str, object]:
    """Build a Model-3 (risk) input payload.

    ``predicted_emissions``, ``fraud_flag`` and ``anomaly_score`` are filled from
    the *real* upstream model outputs by the caller. Challenge/behaviour/penalty
    fields come from the organization's own history (``None`` means "not
    available" and is replaced by a neutral, in-distribution value - never a
    fabricated fraud signal).
    """
    payload: Dict[str, object] = {
        "industry_type": org.industry_type,
        "organization_size": org.organization_size,
        "location": org.location,
        "emission_trend": "stable",
        "fuel_consumption": _draw(_range(contract, "fuel_consumption"), rng, variation),
        "electricity_usage": _draw(_range(contract, "electricity_usage"), rng, variation),
        "renewable_energy_percentage": round(float(np.clip(org.base_renewable + rng.normal(0, 3), 0, 100)), 2),
        "predicted_emissions": round(float(max(predicted_emissions, 0.0)), 2),
        "fraud_flag": int(1 if fraud_flag else 0),
        "anomaly_score": round(float(np.clip(anomaly_score, -1.0, 1.0)), 5),
        "challenge_completion_rate": round(
            float(challenge_completion_rate if challenge_completion_rate is not None
                  else np.clip(rng.normal(55, 20), 0, 100)), 2
        ),
        "behavior_score": round(
            float(behavior_score if behavior_score is not None else np.clip(rng.normal(60, 18), 0, 100)), 2
        ),
        "penalty_history": float(penalty_history if penalty_history is not None else 0.0),
        "carbon_credits_owned": round(float(max(carbon_credits_owned, 0.0)), 2),
    }
    return {f: payload[f] for f in contract.features if f in payload}


def edge_case_emission_payloads(contract: ModelContract, org: OrgProfile) -> List[Dict[str, object]]:
    """Valid domain-boundary inputs (Scenario F).

    These are *valid* values at the edges of the documented domain - they are not
    invalid inputs. Used to probe numerical stability, never written as if they
    were model output.
    """
    payload = emission_payload(contract, org, np.random.default_rng(0), variation=0.0, year=2026)
    variants: List[Dict[str, object]] = []

    zero_energy = dict(payload)
    zero_energy.update({"fuel_consumption": 0.0, "electricity_usage": 0.0})
    variants.append(zero_energy)

    full_renewable = dict(payload)
    full_renewable["renewable_energy_percentage"] = 100.0
    variants.append(full_renewable)

    max_ranges = dict(payload)
    for feature in ("fuel_consumption", "electricity_usage", "production_volume", "machine_hours"):
        r = _range(contract, feature)
        max_ranges[feature] = round(float(r.high), 2)
    variants.append(max_ranges)

    return [{f: v[f] for f in contract.features if f in v} for v in variants]
