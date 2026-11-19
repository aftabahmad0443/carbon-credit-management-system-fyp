"""Phase 10 - blockchain safety and fallback tests.

The blockchain node is NOT required for these tests. They verify the *safety
properties* the system must hold whether or not a chain is reachable:

* an unreachable chain must never produce a fake transaction hash
* an unreachable chain must never mark a transaction "confirmed"
* the off-chain ledger must still record the action (so the app keeps working)
* the reward/penalty ledger stays consistent with the on/off-chain outcome
* transaction status is read from the chain, never assumed

Real on-chain submission is exercised separately by
``scripts/blockchain_check.py`` against a local Hardhat node (opt-in).
"""

from __future__ import annotations

import uuid

import pytest

from app.services import blockchain_service as chain


def _user(client) -> dict:
    email = f"chain-{uuid.uuid4().hex[:10]}@example.com"
    response = client.post("/auth/signup", json={"email": email, "password": "Password123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def _summary(client, headers) -> dict:
    return client.get("/credits/summary", headers=headers).json()["data"]


def test_tx_status_is_read_from_chain_not_assumed():
    """Whatever the chain state, the reported status must be a real one."""
    status = chain.tx_status("0x" + "ab" * 32)
    assert status["status"] in {"pending", "confirmed", "failed", "not_configured", "unknown"}
    # A fabricated hash must never come back "confirmed".
    assert status["status"] != "confirmed"


def test_no_wallet_means_off_chain_and_no_tx_hash(client):
    """A user with no wallet must never get a blockchain tx hash."""
    headers = _user(client)
    body = client.post("/credits/apply-outcome", json={"band": "Excellent", "risk_score": 5}, headers=headers).json()["data"]
    assert body["action"] == "reward"
    assert body.get("tx_hash") is None, "a tx hash was produced without a wallet"
    assert body.get("note", "").startswith("off-chain"), body.get("note")


def test_wallet_link_validation(client):
    headers = _user(client)
    assert client.post("/credits/wallet", json={"address": "not-an-address"}, headers=headers).status_code == 422
    ok = client.post(
        "/credits/wallet", json={"address": "0x" + "11" * 20}, headers=headers
    )
    assert ok.status_code == 200, ok.text
    assert _summary(client, headers)["wallet"] == "0x" + "11" * 20


def test_credits_summary_never_fakes_on_chain_balance(client):
    """When the chain is unreachable, on_chain_balance must be null, not a number."""
    headers = _user(client)
    client.post("/credits/wallet", json={"address": "0x" + "22" * 20}, headers=headers)
    summary = _summary(client, headers)
    if not chain.is_configured() or not _node_reachable():
        assert summary["on_chain_balance"] is None, "a balance was reported without a reachable chain"
    else:
        assert isinstance(summary["on_chain_balance"], (int, float))


def test_reward_recorded_off_chain_when_chain_unreachable(client):
    """The ledger must still reflect the reward even if the chain is down."""
    headers = _user(client)
    client.post("/credits/wallet", json={"address": "0x" + "33" * 20}, headers=headers)
    response = client.post("/credits/apply-outcome", json={"band": "Excellent", "risk_score": 8}, headers=headers)
    body = response.json()["data"]
    assert body["action"] == "reward"
    if not _node_reachable():
        assert body.get("tx_hash") is None
        assert _summary(client, headers)["balance"] == pytest.approx(50.0)


def test_issue_credits_requires_wallet_even_when_eligible(client):
    """Eligibility alone is not enough: a wallet is required to mint."""
    headers = _user(client)
    # Persist an Excellent risk result so eligibility() reports eligible.
    pred = client.post(
        "/emissions/predict",
        json={
            "industry_type": "energy", "organization_size": "large", "location": "Islamabad",
            "year": 2026, "fuel_consumption": 10, "electricity_usage": 10,
            "renewable_energy_percentage": 100, "production_volume": 10, "fleet_size": 1,
            "machine_hours": 1, "historical_emissions": 10,
        },
        headers=headers,
    )
    assert pred.status_code in (200, 503), pred.text
    if pred.status_code != 200:
        pytest.skip("emission model unavailable")
    predicted = pred.json()["data"]["predicted_emissions"]
    client.post(
        "/emissions/risk-score",
        json={
            "industry_type": "energy", "organization_size": "large", "location": "Islamabad",
            "emission_trend": "decreasing", "fuel_consumption": 10, "electricity_usage": 10,
            "renewable_energy_percentage": 100, "predicted_emissions": predicted,
            "fraud_flag": 0, "anomaly_score": 0.2, "challenge_completion_rate": 100,
            "behavior_score": 100, "penalty_history": 0, "carbon_credits_owned": 0,
        },
        headers=headers,
    )
    eligibility = client.get("/credits/eligibility", headers=headers).json()["data"]
    response = client.post("/credits/issue", headers=headers)
    if eligibility["eligible"]:
        # Eligible but no wallet -> must be refused with a wallet reason, never minted off-chain.
        assert response.status_code == 409, response.text
        assert "wallet" in response.json()["error"]["message"].lower()
        assert _summary(client, headers)["balance"] == 0
    else:
        assert response.status_code == 409


def _node_reachable() -> bool:
    if not chain.is_configured():
        return False
    try:
        return bool(chain._ctx()["w3"].is_connected())
    except Exception:  # noqa: BLE001
        return False
