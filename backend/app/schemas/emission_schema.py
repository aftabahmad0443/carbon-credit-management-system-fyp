"""Request/response schemas for the emission, fraud and risk-score endpoints."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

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
    """Case/whitespace-insensitive validator against a fixed vocabulary."""

    def validate(value):
        if isinstance(value, str):
            text = value.strip()
            lowered = text.lower()
            for allowed_value in allowed:
                if lowered == allowed_value or lowered.replace(" ", "_") == allowed_value:
                    return allowed_value
            raise ValueError(f"Unknown {label} '{value}'. Allowed values: {', '.join(allowed)}")
        raise ValueError(f"{label} must be a string")

    return validate


IndustryType = Annotated[Literal[_INDUSTRIES], BeforeValidator(_normalise(_INDUSTRIES, "industry_type"))]
OrganizationSize = Annotated[Literal[_SIZES], BeforeValidator(_normalise(_SIZES, "organization_size"))]
Location = Annotated[Literal[_LOCATIONS], BeforeValidator(_normalise(_LOCATIONS, "location"))]
EmissionTrend = Annotated[Literal[_TRENDS], BeforeValidator(_normalise(_TRENDS, "emission_trend"))]

YEAR_MIN, YEAR_MAX = 2000, 2100


class _StrictModel(BaseModel):
    """Reject unknown fields so a typo cannot silently alter a prediction."""

    model_config = ConfigDict(extra="forbid")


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
    raw_model_output: Optional[float] = None
    clamped_non_negative: Optional[bool] = None
    unit: str
    model_used: str
    model_type: str
    prediction_timestamp: str
    inference_ms: float


class FraudCheckRequest(_StrictModel):
    predicted_emissions: float = Field(ge=0)
    reported_emissions: float = Field(ge=0)
    carbon_credits_owned: float = Field(ge=0)
    credits_bought: float = Field(ge=0)
    credits_sold: float = Field(ge=0)
    transaction_frequency: float = Field(ge=0)


class FraudCheckResponse(BaseModel):
    is_anomaly: bool
    statistical_anomaly: Optional[bool] = None
    double_counting_detected: Optional[bool] = None
    double_counting_reason: Optional[str] = None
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
    anomaly_score: float = Field(ge=-1.0, le=1.0)
    challenge_completion_rate: float = Field(ge=0, le=100)
    behavior_score: float = Field(ge=0, le=100)
    penalty_history: float = Field(ge=0)
    carbon_credits_owned: float = Field(ge=0)


class RiskScoreResponse(BaseModel):
    risk_score: float
    band: str
    decision: str
    reward_credits: Optional[float] = None
    penalty_credits: Optional[float] = None
    grace_period_days: Optional[int] = None
    model_used: str
    model_type: str
    scored_at: str
    inference_ms: float
    shap_explainability: Optional[dict[str, Any]] = None