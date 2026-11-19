"""Request/response schemas for the emission, fraud and risk-score endpoints.

Field names mirror the exact columns each model was trained on
(``ai/training/train_models.py`` and the three notebooks) so a payload can be fed
straight into the saved scikit-learn Pipeline without remapping.

Validation rules here are intentionally stricter than the models' own tolerance:
a trained ``OneHotEncoder(handle_unknown="ignore")`` silently turns an unknown
category into an all-zero vector, and a scaler happily accepts nonsense numbers.
Left unchecked that produces a confident-looking prediction from meaningless
input, so the categorical vocabularies and numeric ranges are pinned to the
training data (``ai/datasets/generate_datasets.py``).

Unknown fields are rejected (``extra="forbid"``) so a typo cannot be dropped
silently and change the meaning of a request.
"""

from __future__ import annotations

from typing import Annotated, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

# Vocabularies from ai/datasets/generate_datasets.py - the data the models saw.
_INDUSTRIES = (
    "manufacturing",
    "agriculture",
    "logistics",
    "energy",
    "textiles",
    "food_processing",
)
_SIZES = ("small", "medium", "large")
_LOCATIONS = ("punjab", "sindh", "kpk", "balochistan", "islamabad")
_TRENDS = ("decreasing", "stable", "increasing")


def _normalise(allowed: tuple[str, ...], label: str):
    """Case/whitespace-insensitive validator against a fixed vocabulary.

    The trained models encode these columns with ``OneHotEncoder``; an unseen
    spelling would silently become an all-zero category and yield a confident but
    meaningless prediction. Normalising here keeps the frontend's free-text
    inputs usable while still rejecting genuinely unknown values.
    """

    def validate(value):
        if isinstance(value, str):
            text = value.strip()
            lowered = text.lower()
            for allowed_value in allowed:
                if lowered == allowed_value:
                    return allowed_value
            # Accept display casing such as "Punjab" / "Food Processing".
            if lowered.replace(" ", "_") == allowed_value:
                return allowed_value
            raise ValueError(f"Unknown {label} '{value}'. Allowed values: {', '.join(allowed)}")
        raise ValueError(f"{label} must be a string")

    return validate


IndustryType = Annotated[Literal[_INDUSTRIES], BeforeValidator(_normalise(_INDUSTRIES, "industry_type"))]
OrganizationSize = Annotated[Literal[_SIZES], BeforeValidator(_normalise(_SIZES, "organization_size"))]
Location = Annotated[Literal[_LOCATIONS], BeforeValidator(_normalise(_LOCATIONS, "location"))]
EmissionTrend = Annotated[Literal[_TRENDS], BeforeValidator(_normalise(_TRENDS, "emission_trend"))]

# The training data spans 2018-2026; allow a generous margin either side.
YEAR_MIN, YEAR_MAX = 2000, 2100


class _StrictModel(BaseModel):
    """Reject unknown fields so a typo cannot silently alter a prediction."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Emission Prediction Model (ai/training/train_models.py -> train_emission)
# ---------------------------------------------------------------------------
class EmissionPredictionRequest(_StrictModel):
    industry_type: IndustryType
    organization_size: OrganizationSize
    location: Location
    year: int = Field(ge=YEAR_MIN, le=YEAR_MAX)
    fuel_consumption: float = Field(ge=0)
    electricity_usage: float = Field(ge=0)
    renewable_energy_percentage: float = Field(ge=0, le=100)
    production_volume: float = Field(ge=0)
    fleet_size: float = Field(ge=0)
    machine_hours: float = Field(ge=0)
    historical_emissions: float = Field(ge=0)


class EmissionPredictionResponse(BaseModel):
    predicted_emissions: float
    unit: str
    model_used: str
    model_type: str
    prediction_timestamp: str
    inference_ms: float


# ---------------------------------------------------------------------------
# Fraud Detection / Anomaly Model (-> train_fraud)
# ---------------------------------------------------------------------------
class FraudCheckRequest(_StrictModel):
    predicted_emissions: float = Field(ge=0)
    reported_emissions: float = Field(ge=0)
    carbon_credits_owned: float = Field(ge=0)
    credits_bought: float = Field(ge=0)
    credits_sold: float = Field(ge=0)
    transaction_frequency: float = Field(ge=0)


class FraudCheckResponse(BaseModel):
    is_anomaly: bool
    anomaly_score: float
    emission_difference: float
    absolute_emission_difference: float
    emission_difference_percentage: float
    model_used: str
    model_type: str
    detection_status: str
    score_interpretation: str
    detection_timestamp: str
    inference_ms: float


# ---------------------------------------------------------------------------
# Human Behavior Change & Emission Risk Scoring Model (-> train_risk)
# ---------------------------------------------------------------------------
class RiskScoreRequest(_StrictModel):
    industry_type: IndustryType
    organization_size: OrganizationSize
    location: Location
    emission_trend: EmissionTrend
    fuel_consumption: float = Field(ge=0)
    electricity_usage: float = Field(ge=0)
    renewable_energy_percentage: float = Field(ge=0, le=100)
    predicted_emissions: float = Field(ge=0)
    fraud_flag: int = Field(ge=0, le=1)
    # IsolationForest decision_function values are small and can be negative.
    anomaly_score: float = Field(ge=-1.0, le=1.0)
    challenge_completion_rate: float = Field(ge=0, le=100)
    behavior_score: float = Field(ge=0, le=100)
    penalty_history: float = Field(ge=0)
    carbon_credits_owned: float = Field(ge=0)


class RiskScoreResponse(BaseModel):
    risk_score: float
    band: str  # Excellent | Alert | Dangerous | Critical
    decision: str
    reward_credits: Optional[float] = None
    penalty_credits: Optional[float] = None
    grace_period_days: Optional[int] = None
    model_used: str
    model_type: str
    scored_at: str
    inference_ms: float
