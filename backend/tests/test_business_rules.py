"""Phase 9 - challenge / reward / penalty business-rule tests.

These are *deterministic* rule tests. They must NOT be confused with AI
predictions: the score values below are supplied directly to the business layer,
exactly as the proposal's bands define them.

Boundaries under test (proposal section 7):
    0-30 Excellent | 31-50 Alert | 51-70 Dangerous | 71-100 Critical

Plus the score edges 0, 30, 31, 50, 51, 70, 71, 100 and the invalid -1 / 101.
"""

from __future__ import annotations

import uuid

import pytest

from app.services.ai.risk_scoring_service import band_for_score
from app.services import credit_service as cs


BOUNDARY_CASES = [
    (0, "Excellent"),
    (15, "Excellent"),
    (30, "Excellent"),
    (30.01, "Alert"),
    (31, "Alert"),
    (50, "Alert"),
    (50.01, "Dangerous"),
    (51, "Dangerous"),
    (70, "Dangerous"),
    (70.01, "Critical"),
    (71, "Critical"),
    (100, "Critical"),
]


@pytest.mark.parametrize("score,expected", BOUNDARY_CASES)
def test_band_boundaries(score, expected):
    assert band_for_score(score) == expected


def test_out_of_range_scores_still_map_safely():
    """The service clips to [0,100]; band_for_score is total for any float."""
    from app.services.ai.features import clip

    assert clip(-5, 0, 100) == 0
    assert clip(150, 0, 100) == 100
    # band_for_score itself must not raise on out-of-range input
    assert band_for_score(-1) == "Excellent"
    assert band_for_score(101) == "Critical"


def test_decision_table_matches_approved_rules():
    assert cs.REWARD_CREDITS == 50.0
    assert cs.GRACE_DAYS == 45
    assert cs.CRITICAL_PENALTY == 50.0
    assert len(cs.CHALLENGES) == 3
    assert cs.ISSUABLE_BANDS == {"Excellent"}


# ---------------------------------------------------------------------------
# Band outcome execution against the real (test) store
# ---------------------------------------------------------------------------
def _user(client) -> dict:
    email = f"rules-{uuid.uuid4().hex[:10]}@example.com"
    response = client.post("/auth/signup", json={"email": email, "password": "Password123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _summary(client, headers) -> dict:
    response = client.get("/credits/summary", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_excellent_awards_credits_and_certificate(client):
    headers = _user(client)
    response = client.post("/credits/apply-outcome", json={"band": "Excellent", "risk_score": 10}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()["data"]
    assert body["action"] == "reward"
    assert body["credits"] == cs.REWARD_CREDITS
    summary = _summary(client, headers)
    assert summary["balance"] == pytest.approx(cs.REWARD_CREDITS)
    assert len(summary["certificates"]) == 1


def test_excellent_outcome_is_idempotent(client):
    """A repeated Excellent outcome must not award twice."""
    headers = _user(client)
    client.post("/credits/apply-outcome", json={"band": "Excellent", "risk_score": 10}, headers=headers)
    second = client.post("/credits/apply-outcome", json={"band": "Excellent", "risk_score": 10}, headers=headers)
    assert second.json()["data"]["action"] == "already_applied"
    assert _summary(client, headers)["balance"] == pytest.approx(cs.REWARD_CREDITS)


def test_alert_creates_challenges(client):
    headers = _user(client)
    response = client.post("/credits/apply-outcome", json={"band": "Alert", "risk_score": 40}, headers=headers)
    assert response.json()["data"]["action"] == "challenges_created"
    assert len(_summary(client, headers)["challenges"]) == len(cs.CHALLENGES)


def test_alert_outcome_is_idempotent(client):
    """A repeated Alert outcome must not create a second challenge set.

    Previously the idempotency guard read ``credit_transactions``, but the Alert
    band writes only to ``challenges`` (defect W-1, fixed).
    """
    headers = _user(client)
    first = client.post("/credits/apply-outcome", json={"band": "Alert", "risk_score": 40}, headers=headers)
    assert first.json()["data"]["action"] == "challenges_created"
    second = client.post("/credits/apply-outcome", json={"band": "Alert", "risk_score": 40}, headers=headers)
    assert second.json()["data"]["action"] == "already_applied"
    challenges = _summary(client, headers)["challenges"]
    assert len(challenges) == len(cs.CHALLENGES), f"expected no duplicates; got {len(challenges)} rows"


def test_dangerous_starts_grace_period(client):
    headers = _user(client)
    response = client.post("/credits/apply-outcome", json={"band": "Dangerous", "risk_score": 60}, headers=headers)
    body = response.json()["data"]
    assert body["action"] == "grace_started"
    assert body["days"] == cs.GRACE_DAYS
    grace = _summary(client, headers)["grace_periods"]
    assert len(grace) == 1 and grace[0]["status"] == "active"


def test_dangerous_grace_can_be_cancelled_when_score_improves(client):
    headers = _user(client)
    client.post("/credits/apply-outcome", json={"band": "Dangerous", "risk_score": 60}, headers=headers)
    response = client.post("/credits/resolve-grace", json={"improved": True}, headers=headers)
    assert response.json()["data"]["outcome"] == "cancelled"


def test_dangerous_grace_not_enforced_before_deadline(client):
    """The penalty must NOT be enforced while the grace window is still open."""
    headers = _user(client)
    client.post("/credits/apply-outcome", json={"band": "Dangerous", "risk_score": 60}, headers=headers)
    response = client.post("/credits/resolve-grace", json={"improved": False}, headers=headers)
    body = response.json()["data"]
    assert body["resolved"] is False
    assert "not over yet" in body["reason"]


def test_resolve_grace_without_period_is_safe(client):
    headers = _user(client)
    response = client.post("/credits/resolve-grace", json={"improved": True}, headers=headers)
    assert response.json()["data"]["resolved"] is False


def test_critical_burns_credits(client):
    headers = _user(client)
    response = client.post("/credits/apply-outcome", json={"band": "Critical", "risk_score": 90}, headers=headers)
    body = response.json()["data"]
    assert body["action"] == "penalty"
    assert body["credits"] == cs.CRITICAL_PENALTY
    assert _summary(client, headers)["balance"] == pytest.approx(-cs.CRITICAL_PENALTY)


def test_critical_outcome_is_idempotent(client):
    headers = _user(client)
    client.post("/credits/apply-outcome", json={"band": "Critical", "risk_score": 90}, headers=headers)
    second = client.post("/credits/apply-outcome", json={"band": "Critical", "risk_score": 90}, headers=headers)
    assert second.json()["data"]["action"] == "already_applied"


def test_apply_outcome_rejects_invalid_band_and_score(client):
    headers = _user(client)
    assert client.post(
        "/credits/apply-outcome", json={"band": "Superb", "risk_score": 10}, headers=headers
    ).status_code == 422
    assert client.post(
        "/credits/apply-outcome", json={"band": "Excellent", "risk_score": 101}, headers=headers
    ).status_code == 422
    assert client.post(
        "/credits/apply-outcome", json={"band": "Excellent", "risk_score": -1}, headers=headers
    ).status_code == 422


def test_complete_challenge_marks_done(client):
    headers = _user(client)
    client.post("/credits/apply-outcome", json={"band": "Alert", "risk_score": 40}, headers=headers)
    challenge = _summary(client, headers)["challenges"][0]
    response = client.post(f"/credits/challenges/{challenge['id']}/complete", headers=headers)
    assert response.status_code == 200
    done = [c for c in _summary(client, headers)["challenges"] if c["id"] == challenge["id"]]
    assert done[0]["status"] == "done"


def test_cannot_complete_another_users_challenge(client):
    """Owner scoping on the update is enforced, and a no-op now reports 404
    instead of a false success (defect W-9, fixed).
    """
    owner = _user(client)
    other = _user(client)
    client.post("/credits/apply-outcome", json={"band": "Alert", "risk_score": 40}, headers=owner)
    challenge = _summary(client, owner)["challenges"][0]
    response = client.post(f"/credits/challenges/{challenge['id']}/complete", headers=other)
    # SECURITY: the owner's row must be untouched.
    still_open = [c for c in _summary(client, owner)["challenges"] if c["id"] == challenge["id"]]
    assert still_open[0]["status"] == "open", "another user modified this user's challenge"
    # A no-op is reported as 404, never as a false success.
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "challenge_not_found"


def test_refund_balance_cannot_exceed_ownership(client):
    """Creating a listing for more credits than owned must be rejected."""
    headers = _user(client)
    response = client.post("/credits/market", json={"amount": 100, "price_per_credit": 5}, headers=headers)
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "insufficient_credits"


def test_issue_credits_requires_eligible_band(client):
    """Production rule: only the Excellent band may issue credits."""
    headers = _user(client)
    # No wallet and no risk history -> must be refused, not silently succeed.
    response = client.post("/credits/issue", headers=headers)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "not_eligible"


def test_eligibility_reports_not_eligible_without_history(client):
    headers = _user(client)
    body = client.get("/credits/eligibility", headers=headers).json()["data"]
    assert body["eligible"] is False
    assert body["band"] is None


@pytest.mark.skipif(
    not (__import__("pathlib").Path(__file__).resolve().parents[1] / "app" / "ml_models"
         / "xgboost_risk_model.pkl").is_file(),
    reason="trained model artifacts are not present",
)
def test_apply_outcome_rejects_band_that_disagrees_with_stored_assessment(client):
    """A client must not be able to assert a band its stored risk result contradicts.

    The server derives the expected band from the caller's own stored risk
    assessment; posting a different one is refused with 409 band_mismatch.
    """
    headers = _user(client)
    # Persist a real risk assessment so the server has an authoritative band.
    pred = client.post(
        "/emissions/predict",
        json={
            "industry_type": "manufacturing", "organization_size": "medium", "location": "Punjab",
            "year": 2026, "fuel_consumption": 1200, "electricity_usage": 8000,
            "renewable_energy_percentage": 15, "production_volume": 5000, "fleet_size": 12,
            "machine_hours": 400, "historical_emissions": 900,
        },
        headers=headers,
    )
    if pred.status_code != 200:
        pytest.skip(f"emission model unavailable: {pred.status_code}")
    predicted = pred.json()["data"]["predicted_emissions"]
    risk = client.post(
        "/emissions/risk-score",
        json={
            "industry_type": "manufacturing", "organization_size": "medium", "location": "Punjab",
            "emission_trend": "increasing", "fuel_consumption": 1200, "electricity_usage": 8000,
            "renewable_energy_percentage": 15, "predicted_emissions": predicted,
            "fraud_flag": 0, "anomaly_score": 0.05, "challenge_completion_rate": 60,
            "behavior_score": 70, "penalty_history": 0, "carbon_credits_owned": 40,
        },
        headers=headers,
    ).json()["data"]
    stored_band = risk["band"]

    other_band = "Excellent" if stored_band != "Excellent" else "Critical"
    response = client.post(
        "/credits/apply-outcome", json={"band": other_band, "risk_score": risk["risk_score"]}, headers=headers
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "band_mismatch"

    # The matching band is still accepted.
    ok = client.post(
        "/credits/apply-outcome", json={"band": stored_band, "risk_score": risk["risk_score"]}, headers=headers
    )
    assert ok.status_code == 200, ok.text
