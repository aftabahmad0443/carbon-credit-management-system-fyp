"""Frontend-contract smoke test (Test G).

Runs against a live uvicorn server on 127.0.0.1:8012 using the *exact* request
shapes and field names that ``frontend/src/services/api.js`` sends, and checks
the response fields its pages read. Uses a throwaway SQLite database.

Usage:
    python scripts/frontend_contract_check.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8012"

# Exactly what frontend/src/pages/EmissionsPage.jsx submits.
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
FRAUD_FORM = {
    "predicted_emissions": 900,
    "reported_emissions": 1400,
    "carbon_credits_owned": 40,
    "credits_bought": 10,
    "credits_sold": 2,
    "transaction_frequency": 5,
}
RISK_FORM = {
    "industry_type": "manufacturing",
    "organization_size": "medium",
    "location": "Punjab",
    "emission_trend": "increasing",
    "fuel_consumption": 1200,
    "electricity_usage": 8000,
    "renewable_energy_percentage": 15,
    "predicted_emissions": 900,
    "fraud_flag": 0,
    "anomaly_score": 0,
    "challenge_completion_rate": 60,
    "behavior_score": 70,
    "penalty_history": 0,
    "carbon_credits_owned": 40,
}

FAILURES: list[str] = []
CHECKS = 0


def call(method: str, path: str, body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "{}")


def check(name: str, condition: bool, detail: str = "") -> None:
    global CHECKS
    CHECKS += 1
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def main() -> int:
    print("Test G - frontend API contract over a live server\n")

    # --- the client's plain request() envelope -----------------------------
    status, health = call("GET", "/health")
    check("GET /health -> 200", status == 200, str(status))
    check("envelope has success/data", health.get("success") is True and "data" in health)

    # --- signup exactly as api.signup(email, password, fullName) ------------
    email = f"frontend-contract-{uuid.uuid4().hex[:10]}@example.com"
    status, signup = call(
        "POST", "/auth/signup", {"email": email, "password": "Password123", "full_name": "Frontend Test"}
    )
    check("POST /auth/signup -> 200", status == 200, str(status))
    token = (signup.get("data") or {}).get("access_token")
    check("signup returns data.access_token", bool(token))

    # --- api.me() ----------------------------------------------------------
    status, me = call("GET", "/auth/me", token=token)
    check("GET /auth/me -> 200", status == 200, str(status))
    check("me returns data.user.email", (me.get("data") or {}).get("user", {}).get("email") == email)

    # --- api.predictEmission(payload) -> result.predicted_emissions/.model_used
    status, pred = call("POST", "/emissions/predict", EMISSION_FORM, token)
    check("POST /emissions/predict -> 200", status == 200, str(status))
    pdata = pred.get("data") or {}
    check("predict returns numeric predicted_emissions", isinstance(pdata.get("predicted_emissions"), (int, float)))
    check("predict returns model_used", bool(pdata.get("model_used")))
    check("EmissionsPage .toFixed(2) works", hasattr(pdata.get("predicted_emissions", 0), "__float__"))

    # --- api.checkFraud(payload) -> is_anomaly/.anomaly_score/.emission_difference/.emission_difference_percentage
    status, fraud = call("POST", "/emissions/fraud-check", FRAUD_FORM, token)
    check("POST /emissions/fraud-check -> 200", status == 200, str(status))
    fdata = fraud.get("data") or {}
    for field in ("is_anomaly", "anomaly_score", "emission_difference", "emission_difference_percentage"):
        check(f"fraud returns {field}", field in fdata)

    # --- api.getRiskScore(payload) -> risk_score/.band/.decision -----------------
    status, risk = call("POST", "/emissions/risk-score", RISK_FORM, token)
    check("POST /emissions/risk-score -> 200", status == 200, str(status))
    rdata = risk.get("data") or {}
    for field in ("risk_score", "band", "decision"):
        check(f"risk returns {field}", field in rdata)
    check("risk band on approved scale", rdata.get("band") in {"Excellent", "Alert", "Dangerous", "Critical"})

    # --- api.latestEmissions() --------------------------------------------
    status, latest = call("GET", "/emissions/latest", token=token)
    check("GET /emissions/latest -> 200", status == 200, str(status))
    ldata = latest.get("data") or {}
    check("latest has prediction/fraud/risk keys", {"prediction", "fraud", "risk"} <= set(ldata))

    # --- api.creditsSummary() (dashboard reads risk results / ledger) ------
    status, credits = call("GET", "/credits/summary", token=token)
    check("GET /credits/summary -> 200", status == 200, str(status))

    # --- api.getRiskScore() -> ApplyOutcome -> api.applyOutcome(band, score)
    status, applied = call(
        "POST", "/credits/apply-outcome", {"band": rdata.get("band"), "risk_score": rdata.get("risk_score")}, token
    )
    check("POST /credits/apply-outcome -> 200", status == 200, str(status))
    check("apply-outcome returns action", "action" in (applied.get("data") or {}))

    # --- error envelope shape the React ApiError parses --------------------
    status, bad = call("POST", "/emissions/predict", dict(EMISSION_FORM, industry_type="nope"), token)
    check("invalid categorical -> 422", status == 422, str(status))
    check("error envelope has error.code/.message",
          "code" in (bad.get("error") or {}) and "message" in (bad.get("error") or {}))

    status, _ = call("GET", "/emissions/latest")
    check("unauthenticated -> 401", status == 401, str(status))

    print(f"\n{CHECKS - len(FAILURES)}/{CHECKS} checks passed")
    if FAILURES:
        print("Failed:", ", ".join(FAILURES))
        return 1
    print("Frontend contract satisfied.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
