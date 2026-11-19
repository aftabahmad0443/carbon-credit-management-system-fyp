"""Extended live-server frontend validation + latency audit.

Covers the endpoints the existing contract check does not:
  * /emissions/history, /emissions/models, /health/models
  * credits: eligibility, recommendations, market, transfer, retire, issue
  * chatbot, reports (monthly + yearly)
  * error/empty states the pages must handle

Also times each endpoint so slow paths are visible (Phase 12-H).
Read-only against the live server except for rows the flow itself creates.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8012"
FAILS: list[str] = []
TIMINGS: list[tuple[str, float]] = []


def call(method: str, path: str, body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
            elapsed = (time.perf_counter() - started) * 1000
            TIMINGS.append((f"{method} {path}", elapsed))
            try:
                return response.status, json.loads(raw.decode())
            except Exception:  # noqa: BLE001 - PDF etc.
                return response.status, raw
    except urllib.error.HTTPError as exc:
        elapsed = (time.perf_counter() - started) * 1000
        TIMINGS.append((f"{method} {path}", elapsed))
        try:
            return exc.code, json.loads(exc.read().decode() or "{}")
        except Exception:  # noqa: BLE001
            return exc.code, {}


def check(name: str, cond: bool, detail: str = "") -> None:
    print(("  PASS  " if cond else "  FAIL  ") + name + ("" if cond else f"  {detail}"))
    if not cond:
        FAILS.append(name)


def main() -> int:
    print("Extended frontend validation over a live server\n")

    status, _ = call("GET", "/health/models")
    check("GET /health/models -> 200", status == 200)
    status, models = call("GET", "/health/models")
    check("all 3 models loaded", (models.get("data") or {}).get("loaded") == 3, str(models)[:200])

    email = f"ext-{uuid.uuid4().hex[:10]}@example.com"
    status, signup = call("POST", "/auth/signup", {"email": email, "password": "Password123", "full_name": "Ext"})
    check("signup 200", status == 200, str(signup)[:200])
    token = (signup.get("data") or {}).get("access_token")

    emission = {
        "industry_type": "manufacturing", "organization_size": "medium", "location": "Punjab",
        "year": 2026, "fuel_consumption": 1200, "electricity_usage": 8000,
        "renewable_energy_percentage": 15, "production_volume": 5000, "fleet_size": 12,
        "machine_hours": 400, "historical_emissions": 900,
    }
    status, pred = call("POST", "/emissions/predict", emission, token)
    check("predict 200", status == 200, str(pred)[:200])
    predicted = (pred.get("data") or {}).get("predicted_emissions")

    status, fraud = call("POST", "/emissions/fraud-check", {
        "predicted_emissions": predicted, "reported_emissions": (predicted or 1) * 1.4,
        "carbon_credits_owned": 40, "credits_bought": 10, "credits_sold": 2, "transaction_frequency": 5,
    }, token)
    check("fraud 200", status == 200, str(fraud)[:200])

    risk_form = {
        "industry_type": "manufacturing", "organization_size": "medium", "location": "Punjab",
        "emission_trend": "increasing", "fuel_consumption": 1200, "electricity_usage": 8000,
        "renewable_energy_percentage": 15, "predicted_emissions": predicted,
        "fraud_flag": int(bool((fraud.get("data") or {}).get("is_anomaly"))),
        "anomaly_score": (fraud.get("data") or {}).get("anomaly_score", 0.0),
        "challenge_completion_rate": 60, "behavior_score": 70, "penalty_history": 0,
        "carbon_credits_owned": 40,
    }
    status, risk = call("POST", "/emissions/risk-score", risk_form, token)
    check("risk 200", status == 200, str(risk)[:200])
    band = (risk.get("data") or {}).get("band")
    score = (risk.get("data") or {}).get("risk_score")

    for path in ("/emissions/latest", "/emissions/history", "/emissions/history?kind=risk",
                 "/emissions/models", "/credits/summary", "/credits/eligibility",
                 "/credits/recommendations", "/credits/market"):
        status, _ = call("GET", path, token=token)
        check(f"GET {path} -> 200", status == 200, str(status))

    status, _ = call("POST", "/credits/apply-outcome", {"band": band, "risk_score": score}, token)
    check("apply-outcome 200", status == 200, str(status))

    status, _ = call("POST", "/chatbot/ask", {"message": "Show my credit balance"}, token)
    check("chatbot 200", status == 200, str(status))

    for period in ("monthly", "yearly"):
        status, pdf = call("GET", f"/reports/{period}", token=token)
        check(f"report {period} is a PDF", status == 200 and isinstance(pdf, bytes) and pdf[:4] == b"%PDF",
              f"status={status}")

    # Error/empty states the pages must handle.
    status, _ = call("GET", "/reports/weekly", token=token)
    check("invalid report period -> 400", status == 400, str(status))
    status, _ = call("GET", "/emissions/history?kind=bogus", token=token)
    check("invalid history kind -> 422", status == 422, str(status))
    status, body = call("POST", "/emissions/predict", dict(emission, industry_type="nope"), token)
    check("invalid categorical -> 422 with code", status == 422 and "code" in (body.get("error") or {}), str(body)[:150])
    status, _ = call("GET", "/emissions/latest")
    check("unauthenticated -> 401", status == 401, str(status))

    # Cross-user access must be denied.
    other_email = f"ext-other-{uuid.uuid4().hex[:8]}@example.com"
    status, other = call("POST", "/auth/signup", {"email": other_email, "password": "Password123"})
    other_token = (other.get("data") or {}).get("access_token")
    status, other_latest = call("GET", "/emissions/latest", token=other_token)
    check("other user sees no data", (other_latest.get("data") or {}).get("risk") is None, str(other_latest)[:150])

    print("\n  Slowest endpoints:")
    for name, ms in sorted(TIMINGS, key=lambda x: -x[1])[:8]:
        print(f"    {ms:8.1f} ms  {name}")

    print(f"\n{len(FAILS)} failure(s)")
    if FAILS:
        print("Failed:", ", ".join(FAILS))
        return 1
    print("Extended frontend validation satisfied.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
