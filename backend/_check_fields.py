"""Confirm backend field names vs. what the frontend reads."""
import json
import time
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8000"


def call(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


stamp = str(int(time.time() * 1000))
email = "fields-" + stamp + "@example.com"
_, b = call("POST", "/auth/signup", {"email": email, "password": "Password123", "full_name": "Fields"})
tok = b["data"]["access_token"]
uid = b["data"]["user"]["id"]

# Submit one prediction + one risk score so /emissions/latest returns data.
_, pred = call("POST", "/emissions/predict", {
    "industry_type": "manufacturing", "organization_size": "medium", "location": "Punjab",
    "year": 2026, "fuel_consumption": 1200, "electricity_usage": 8000,
    "renewable_energy_percentage": 15, "production_volume": 5000, "fleet_size": 12,
    "machine_hours": 400, "historical_emissions": 900,
}, token=tok)
print("predict status fields:", list(pred.get("data", {}).keys()))

_, risk = call("POST", "/emissions/risk-score", {
    "industry_type": "manufacturing", "organization_size": "medium", "location": "Punjab",
    "emission_trend": "increasing", "fuel_consumption": 1200, "electricity_usage": 8000,
    "renewable_energy_percentage": 15, "predicted_emissions": 900, "fraud_flag": 0,
    "anomaly_score": 0, "challenge_completion_rate": 60, "behavior_score": 70,
    "penalty_history": 0, "carbon_credits_owned": 40,
}, token=tok)
print("risk status fields:", list(risk.get("data", {}).keys()))

print("")
print("=== /emissions/latest ===")
s, latest = call("GET", "/emissions/latest", token=tok)
print("status:", s)
print(json.dumps(latest, indent=2)[:900])
print("")
print("frontend reads: latest.prediction.input.historical_emissions ->",
      (latest.get("data", {}).get("prediction") or {}).get("input", {}).get("historical_emissions"))
print("frontend reads: latest.prediction.result.predicted_emissions ->",
      (latest.get("data", {}).get("prediction") or {}).get("result", {}).get("predicted_emissions"))
print("frontend reads: latest.risk.result.risk_score ->",
      (latest.get("data", {}).get("risk") or {}).get("result", {}).get("risk_score"))
print("frontend reads: latest.risk.result.band ->",
      (latest.get("data", {}).get("risk") or {}).get("result", {}).get("band"))

print("")
print("=== /credits/summary ===")
s, cs = call("GET", "/credits/summary", token=tok)
print("status:", s)
print("frontend reads: credits.balance ->", cs.get("data", {}).get("balance"))
print("grace_periods is list:", isinstance(cs.get("data", {}).get("grace_periods"), list))
print("challenges is list:", isinstance(cs.get("data", {}).get("challenges"), list))
print("certificates is list:", isinstance(cs.get("data", {}).get("certificates"), list))
print("transactions is list:", isinstance(cs.get("data", {}).get("transactions"), list))
