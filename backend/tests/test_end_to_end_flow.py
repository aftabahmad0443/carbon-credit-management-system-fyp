"""Phase 7 - end-to-end data-flow test across the real system.

Flow exercised (following the models' real feature dependencies):

    Demo user -> auth -> organisation profile -> emission input
      -> backend validation -> DB persistence
      -> Model 1 emission prediction -> prediction persisted
      -> Model 2 anomaly detection (consumes Model 1's real output) -> persisted
      -> Model 3 risk scoring (consumes Model 1 + 2 real outputs) -> persisted
      -> business decision (band) -> reward / challenge / grace / penalty
      -> DB update -> summary the frontend dashboard reads

Uses the real HTTP endpoints through FastAPI's TestClient (so auth, validation
and persistence are all exercised), the real trained artifacts, and the same
throwaway SQLite store the rest of the suite uses (see conftest.py).
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

MODELS_DIR = Path(__file__).resolve().parents[1] / "app" / "ml_models"
_HAS_MODELS = (MODELS_DIR / "xgboost_emission_model.pkl").is_file()
requires_models = pytest.mark.skipif(not _HAS_MODELS, reason="trained model artifacts are not present")

EMISSION_FORM = {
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


def _signup(client, label="e2e") -> dict:
    email = f"{label}-{uuid.uuid4().hex[:10]}@example.com"
    response = client.post(
        "/auth/signup", json={"email": email, "password": "Password123", "full_name": "E2E User"}
    )
    assert response.status_code == 200, f"stage=auth.signup {response.text}"
    token = response.json()["data"]["access_token"]
    assert token, "stage=auth.token"
    return {"Authorization": f"Bearer {token}"}


def _risk_form(predicted: float) -> dict:
    """Build a valid Model-3 payload from a real Model-1 prediction."""
    return {
        "industry_type": "manufacturing",
        "organization_size": "medium",
        "location": "Punjab",
        "emission_trend": "stable",
        "fuel_consumption": 1200,
        "electricity_usage": 8000,
        "renewable_energy_percentage": 15,
        "predicted_emissions": predicted,
        "fraud_flag": 0,
        "anomaly_score": 0.05,
        "challenge_completion_rate": 60,
        "behavior_score": 70,
        "penalty_history": 0,
        "carbon_credits_owned": 40,
    }


@requires_models
def test_full_data_flow(client):
    headers = _signup(client)

    # --- auth -------------------------------------------------------------
    assert client.get("/auth/me", headers=headers).status_code == 200, "stage=auth.me"

    # --- Model 1: emission prediction ------------------------------------
    pred_resp = client.post("/emissions/predict", json=EMISSION_FORM, headers=headers)
    assert pred_resp.status_code == 200, f"stage=model1.predict {pred_resp.text}"
    pred = pred_resp.json()["data"]
    assert isinstance(pred["predicted_emissions"], (int, float)), "stage=model1.numeric"
    assert pred["predicted_emissions"] > 0, "stage=model1.positive"

    # --- Model 2: anomaly detection consumes Model 1's real output --------
    fraud_body = {
        "predicted_emissions": pred["predicted_emissions"],
        "reported_emissions": pred["predicted_emissions"] * 1.6,
        "carbon_credits_owned": 40,
        "credits_bought": 10,
        "credits_sold": 2,
        "transaction_frequency": 5,
    }
    fraud_resp = client.post("/emissions/fraud-check", json=fraud_body, headers=headers)
    assert fraud_resp.status_code == 200, f"stage=model2.fraud {fraud_resp.text}"
    fraud = fraud_resp.json()["data"]
    assert isinstance(fraud["is_anomaly"], bool), "stage=model2.flag"
    assert fraud["emission_difference"] == pytest.approx(
        fraud_body["reported_emissions"] - pred["predicted_emissions"], rel=1e-6
    ), "stage=model2.derived_diff"

    # --- Model 3: risk consumes Model 1 + Model 2 real outputs -----------
    risk_body = _risk_form(pred["predicted_emissions"])
    risk_body["fraud_flag"] = int(bool(fraud["is_anomaly"]))
    risk_body["anomaly_score"] = fraud["anomaly_score"]
    risk_resp = client.post("/emissions/risk-score", json=risk_body, headers=headers)
    assert risk_resp.status_code == 200, f"stage=model3.risk {risk_resp.text}"
    risk = risk_resp.json()["data"]
    assert risk["band"] in {"Excellent", "Alert", "Dangerous", "Critical"}, "stage=model3.band"

    # --- persistence + retrieval -----------------------------------------
    latest = client.get("/emissions/latest", headers=headers)
    assert latest.status_code == 200, "stage=db.latest.status"
    data = latest.json()["data"]
    for kind in ("prediction", "fraud", "risk"):
        assert data[kind] is not None, f"stage=db.latest.{kind}"
    assert data["prediction"]["result"]["predicted_emissions"] == pytest.approx(
        pred["predicted_emissions"]
    ), "stage=db.persisted_prediction"

    history = client.get("/emissions/history?kind=risk", headers=headers)
    assert history.status_code == 200 and len(history.json()["data"]) >= 1, "stage=db.history"

    # --- business decision ------------------------------------------------
    applied = client.post(
        "/credits/apply-outcome",
        json={"band": risk["band"], "risk_score": risk["risk_score"]},
        headers=headers,
    )
    assert applied.status_code == 200, f"stage=business.apply {applied.text}"
    assert "action" in applied.json()["data"], "stage=business.action"

    # --- dashboard-facing summary ----------------------------------------
    summary = client.get("/credits/summary", headers=headers)
    assert summary.status_code == 200, "stage=dashboard.credits_summary"
    body = summary.json()["data"]
    for key in ("wallet", "balance", "transactions", "challenges", "grace_periods", "certificates"):
        assert key in body, f"stage=dashboard.{key}"

    # --- chatbot answers from the caller's own data ----------------------
    chat = client.post("/chatbot/ask", json={"message": "What is my risk score?"}, headers=headers)
    assert chat.status_code == 200, f"stage=chatbot {chat.text}"
    assert "risk score" in chat.json()["data"]["reply"].lower(), "stage=chatbot.reply"

    # --- report generation ------------------------------------------------
    report = client.get("/reports/monthly", headers=headers)
    assert report.status_code == 200, f"stage=report {report.text}"
    assert report.content[:4] == b"%PDF", "stage=report.pdf_magic"


@requires_models
def test_owner_isolation_end_to_end(client):
    """A user must never see another user's persisted model results."""
    owner = _signup(client, "owner")
    other = _signup(client, "other")

    pred = client.post("/emissions/predict", json=EMISSION_FORM, headers=owner).json()["data"]
    response = client.post(
        "/emissions/risk-score", json=_risk_form(pred["predicted_emissions"]), headers=owner
    )
    assert response.status_code == 200, f"stage=setup.risk {response.text}"

    other_latest = client.get("/emissions/latest", headers=other).json()["data"]
    assert other_latest["risk"] is None, "stage=isolation.risk_visible"

    other_history = client.get("/emissions/history", headers=other).json()["data"]
    assert other_history == [], "stage=isolation.history_visible"
