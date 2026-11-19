"""Tests for the AI integration layer and the /emissions + /health/models APIs.

These exercise the *real* trained artifacts in ``app/ml_models`` - no models are
mocked. The suite is skipped (not failed) when the artifacts are absent so the
rest of the backend can still be developed without them.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = BACKEND_ROOT / "app" / "ml_models"

EMISSION_PAYLOAD = {
    "industry_type": "manufacturing",
    "organization_size": "medium",
    "location": "Punjab",
    "year": 2026,
    "fuel_consumption": 1200,
    "electricity_usage": 8000,
    "renewable_energy_percentage": 15,
    "production_volume": 5000,
    "fleet_size": 12,
    "machine_hours": 400,
    "historical_emissions": 900,
}

FRAUD_PAYLOAD = {
    "predicted_emissions": 900,
    "reported_emissions": 1400,
    "carbon_credits_owned": 40,
    "credits_bought": 10,
    "credits_sold": 2,
    "transaction_frequency": 5,
}

RISK_PAYLOAD = {
    "industry_type": "manufacturing",
    "organization_size": "medium",
    "location": "Punjab",
    "emission_trend": "increasing",
    "fuel_consumption": 1200,
    "electricity_usage": 8000,
    "renewable_energy_percentage": 15,
    "predicted_emissions": 900,
    "fraud_flag": 0,
    "anomaly_score": 0.0,
    "challenge_completion_rate": 60,
    "behavior_score": 70,
    "penalty_history": 0,
    "carbon_credits_owned": 40,
}

_HAS_MODELS = all(
    (MODELS_DIR / name).is_file()
    for name in ("xgboost_emission_model.pkl", "isolation_forest_fraud.pkl", "xgboost_risk_model.pkl")
)

requires_models = pytest.mark.skipif(not _HAS_MODELS, reason="trained model artifacts are not present")


def _auth_headers(client) -> dict:
    email = f"ai-test-{uuid.uuid4().hex[:10]}@example.com"
    signup = client.post(
        "/auth/signup",
        json={"email": email, "password": "Password123", "full_name": "AI Tester"},
    )
    assert signup.status_code == 200, signup.text
    token = signup.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Test A - model loading
# ---------------------------------------------------------------------------
@requires_models
def test_a1_loader_reports_all_three_models_loaded():
    from app.services.ai.model_loader import get_loader

    report = {entry["key"]: entry for entry in get_loader().status()}
    assert set(report) == {"emission", "fraud", "risk"}
    for key, entry in report.items():
        assert entry["loaded"] is True, (key, entry)
        assert entry["features"], f"{key} model reported no input features"


@requires_models
def test_a2_loader_verifies_feature_schema_from_artifact():
    from app.services.ai import model_loader

    loader = model_loader.get_loader()
    # The emission artifact must expose exactly the training column order.
    emission = loader.get("emission")
    assert emission.feature_names_in == list(model_loader.EMISSION_SPEC.required_features)
    fraud = loader.get("fraud")
    assert fraud.feature_names_in == list(model_loader.FRAUD_SPEC.required_features)
    risk = loader.get("risk")
    assert risk.feature_names_in == list(model_loader.RISK_SPEC.required_features)


@requires_models
def test_a3_models_are_cached_not_reloaded():
    from app.services.ai.model_loader import get_loader

    loader = get_loader()
    assert loader.get("emission") is loader.get("emission")
    assert loader.get("fraud") is loader.get("fraud")
    assert loader.get("risk") is loader.get("risk")


def test_a4_missing_model_raises_clear_error(tmp_path):
    from app.services.ai.model_loader import ModelLoader, ModelNotLoaded

    loader = ModelLoader(models_dir=tmp_path)
    with pytest.raises(ModelNotLoaded) as excinfo:
        loader.get("emission")
    assert "xgboost_emission_model.pkl" in str(excinfo.value)


def test_a5_corrupt_model_raises_clear_error(tmp_path):
    from app.services.ai.model_loader import ModelCorruptError, ModelLoader

    (tmp_path / "xgboost_emission_model.pkl").write_bytes(b"this is not a pickle")
    loader = ModelLoader(models_dir=tmp_path)
    with pytest.raises(ModelCorruptError):
        loader.get("emission")


def test_a6_health_models_endpoint_reports_status(client):
    response = client.get("/health/models")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total"] == 3
    assert {m["key"] for m in data["models"]} == {"emission", "fraud", "risk"}


# ---------------------------------------------------------------------------
# Test B - real inference
# ---------------------------------------------------------------------------
@requires_models
def test_b1_emission_prediction_returns_real_value(client):
    headers = _auth_headers(client)
    response = client.post("/emissions/predict", json=EMISSION_PAYLOAD, headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert isinstance(data["predicted_emissions"], float)
    # A real emission model can never produce a negative tonnage.
    assert data["predicted_emissions"] > 0
    assert data["unit"] == "tCO2e"
    assert data["model_used"].endswith(".pkl")
    assert data["prediction_timestamp"]


@requires_models
def test_b2_fraud_check_reports_anomaly_and_score(client):
    headers = _auth_headers(client)
    response = client.post("/emissions/fraud-check", json=FRAUD_PAYLOAD, headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert isinstance(data["is_anomaly"], bool)
    assert isinstance(data["anomaly_score"], float)
    assert data["detection_status"] in {"anomaly_detected", "normal"}
    # 55% deviation from the prediction is genuinely unusual.
    assert data["is_anomaly"] is True
    assert data["emission_difference"] == pytest.approx(500.0)


@requires_models
def test_b3_fraud_percentage_matches_training_formula(client):
    """The engineered percentage must equal |diff| / max(|predicted|, 1e-6) * 100."""
    headers = _auth_headers(client)
    payload = dict(FRAUD_PAYLOAD, predicted_emissions=0.0, reported_emissions=500.0)
    response = client.post("/emissions/fraud-check", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    # Training formula: |500 - 0| / 1e-6 * 100 -> a very large number, never 0.
    assert data["emission_difference_percentage"] > 1_000_000


@requires_models
def test_b4_risk_score_is_clipped_to_0_100_and_banded(client):
    headers = _auth_headers(client)
    response = client.post("/emissions/risk-score", json=RISK_PAYLOAD, headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert 0.0 <= data["risk_score"] <= 100.0
    assert data["band"] in {"Excellent", "Alert", "Dangerous", "Critical"}
    assert data["decision"]


def test_b5_band_boundaries_are_the_approved_ones():
    from app.services.ai.risk_scoring_service import band_for_score

    assert band_for_score(0) == "Excellent"
    assert band_for_score(30) == "Excellent"
    assert band_for_score(30.01) == "Alert"
    assert band_for_score(50) == "Alert"
    assert band_for_score(50.01) == "Dangerous"
    assert band_for_score(70) == "Dangerous"
    assert band_for_score(70.01) == "Critical"
    assert band_for_score(100) == "Critical"


# ---------------------------------------------------------------------------
# Test C - invalid inputs
# ---------------------------------------------------------------------------
def test_c1_unknown_categorical_is_rejected(client):
    headers = _auth_headers(client)
    for field, value in (
        ("industry_type", "nonsense_corp"),
        ("location", "Mars"),
        ("organization_size", "gigantic"),
    ):
        payload = dict(EMISSION_PAYLOAD, **{field: value})
        response = client.post("/emissions/predict", json=payload, headers=headers)
        assert response.status_code == 422, (field, response.text)


def test_c2_invalid_numeric_ranges_are_rejected(client):
    headers = _auth_headers(client)
    for field, value in (
        ("year", 99999),
        ("fuel_consumption", -5),
        ("renewable_energy_percentage", 150),
    ):
        payload = dict(EMISSION_PAYLOAD, **{field: value})
        response = client.post("/emissions/predict", json=payload, headers=headers)
        assert response.status_code == 422, (field, response.text)


def test_c3_wrong_types_are_rejected(client):
    headers = _auth_headers(client)
    response = client.post(
        "/emissions/predict", json=dict(EMISSION_PAYLOAD, fuel_consumption="lots"), headers=headers
    )
    assert response.status_code == 422


def test_c4_missing_field_is_rejected_with_detail(client):
    headers = _auth_headers(client)
    payload = dict(EMISSION_PAYLOAD)
    payload.pop("machine_hours")
    response = client.post("/emissions/predict", json=payload, headers=headers)
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert any("machine_hours" in str(err) for err in body["error"]["details"])


def test_c5_unknown_extra_field_is_rejected(client):
    headers = _auth_headers(client)
    response = client.post(
        "/emissions/predict", json=dict(EMISSION_PAYLOAD, typo_field=1), headers=headers
    )
    assert response.status_code == 422


def test_c6_categoricals_are_normalised_case_insensitively(client):
    """The frontend uses text inputs; casing differences must still work."""
    from app.schemas.emission_schema import EmissionPredictionRequest

    payload = dict(EMISSION_PAYLOAD, industry_type="Manufacturing", location="punjab")
    model = EmissionPredictionRequest(**payload)
    assert model.industry_type == "manufacturing"
    assert model.location == "punjab"


# ---------------------------------------------------------------------------
# Test D - database integration
# ---------------------------------------------------------------------------
@requires_models
def test_d1_results_are_persisted_and_retrievable(client):
    headers = _auth_headers(client)
    assert client.post("/emissions/predict", json=EMISSION_PAYLOAD, headers=headers).status_code == 200
    assert client.post("/emissions/fraud-check", json=FRAUD_PAYLOAD, headers=headers).status_code == 200
    assert client.post("/emissions/risk-score", json=RISK_PAYLOAD, headers=headers).status_code == 200

    latest = client.get("/emissions/latest", headers=headers)
    assert latest.status_code == 200
    data = latest.json()["data"]
    for kind in ("prediction", "fraud", "risk"):
        assert data[kind] is not None, kind
    # Field names the dashboard reads.
    assert "predicted_emissions" in data["prediction"]["result"]
    assert "is_anomaly" in data["fraud"]["result"]
    assert "risk_score" in data["risk"]["result"]
    assert "band" in data["risk"]["result"]

    history = client.get("/emissions/history?kind=risk", headers=headers)
    assert history.status_code == 200
    assert len(history.json()["data"]) >= 1


def test_d2_history_rejects_unknown_kind(client):
    headers = _auth_headers(client)
    assert client.get("/emissions/history?kind=bogus", headers=headers).status_code == 422


def test_d3_records_are_scoped_to_the_owner(client):
    owner = _auth_headers(client)
    other = _auth_headers(client)
    if not _HAS_MODELS:
        pytest.skip("trained model artifacts are not present")
    client.post("/emissions/risk-score", json=RISK_PAYLOAD, headers=owner)
    # A different user must not see the first user's records.
    other_latest = client.get("/emissions/latest", headers=other).json()["data"]
    assert other_latest["risk"] is None


# ---------------------------------------------------------------------------
# Test E - authentication
# ---------------------------------------------------------------------------
def test_e1_protected_endpoints_require_authentication(client):
    for method, path, payload in (
        ("post", "/emissions/predict", EMISSION_PAYLOAD),
        ("post", "/emissions/fraud-check", FRAUD_PAYLOAD),
        ("post", "/emissions/risk-score", RISK_PAYLOAD),
        ("get", "/emissions/latest", None),
        ("get", "/emissions/history", None),
        ("get", "/emissions/models", None),
    ):
        kwargs = {"json": payload} if payload is not None else {}
        response = getattr(client, method)(path, **kwargs)
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "not_authenticated"


def test_e2_invalid_token_is_rejected(client):
    response = client.post(
        "/emissions/predict",
        json=EMISSION_PAYLOAD,
        headers={"Authorization": "Bearer not-a-real-token"},
    )
    assert response.status_code == 401


def test_e3_malformed_authorization_header_is_rejected(client):
    response = client.post(
        "/emissions/predict",
        json=EMISSION_PAYLOAD,
        headers={"Authorization": "Token not-a-bearer-scheme"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_authorization_header"


# ---------------------------------------------------------------------------
# Test F - integrated workflow
# ---------------------------------------------------------------------------
@requires_models
def test_f1_emission_to_fraud_to_risk_workflow(client):
    """Emission record -> prediction -> anomaly analysis -> risk score -> storage."""
    from app.services.ai.model_manager import get_model_manager

    manager = get_model_manager()

    emission = manager.predict_emission(EMISSION_PAYLOAD)
    assert emission["predicted_emissions"] > 0

    # The fraud model consumes the emission model's real output.
    reported = emission["predicted_emissions"] * 1.6
    fraud = manager.analyse_fraud_with_prediction(
        {},
        {
            "predicted_emissions": emission["predicted_emissions"],
            "reported_emissions": reported,
            "carbon_credits_owned": 40,
            "credits_bought": 10,
            "credits_sold": 2,
            "transaction_frequency": 5,
        },
    )
    assert fraud["predicted_emissions"] == emission["predicted_emissions"]
    fraud_result = fraud["fraud"]
    # The percentage is computed against the emission model's real prediction.
    assert fraud_result["emission_difference"] == pytest.approx(
        reported - emission["predicted_emissions"]
    )

    # The risk model consumes the fraud model's real output.
    risk = manager.score_risk_from_results(
        {
            "industry_type": "manufacturing",
            "organization_size": "medium",
            "location": "Punjab",
            "emission_trend": "increasing",
            "fuel_consumption": 1200,
            "electricity_usage": 8000,
            "renewable_energy_percentage": 15,
            "challenge_completion_rate": 60,
            "behavior_score": 70,
            "penalty_history": 0,
            "carbon_credits_owned": 40,
        },
        fraud_result=fraud_result,
        emission_result=emission,
    )
    assert 0.0 <= risk["risk_score"] <= 100.0
    assert risk["band"] in {"Excellent", "Alert", "Dangerous", "Critical"}
    # fraud_flag/anomaly_score came from the fraud model, not the caller.
    assert risk["fraud_anomaly_score"] == fraud_result["anomaly_score"]


@requires_models
def test_f2_chain_fills_predicted_emissions_from_emission_model():
    from app.services.ai.model_manager import get_model_manager

    manager = get_model_manager()
    result = manager.analyse_fraud_with_prediction(
        EMISSION_PAYLOAD,
        {
            "reported_emissions": 100,
            "carbon_credits_owned": 10,
            "credits_bought": 1,
            "credits_sold": 0,
            "transaction_frequency": 2,
        },
    )
    assert result["emission"] is not None
    assert result["predicted_emissions"] == result["emission"]["predicted_emissions"]


@requires_models
def test_f3_models_remain_independently_callable():
    """Chaining must be optional: each service works with its own inputs alone."""
    from app.services.ai.model_manager import get_model_manager

    manager = get_model_manager()
    assert manager.predict_emission(EMISSION_PAYLOAD)["predicted_emissions"] > 0
    assert "anomaly_score" in manager.detect_fraud(FRAUD_PAYLOAD)
    assert "risk_score" in manager.score_risk(RISK_PAYLOAD)
