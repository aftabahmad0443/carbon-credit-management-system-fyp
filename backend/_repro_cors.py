"""Reproduce the EXACT request the dashboard makes, from the browser origin."""
import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
ORIGIN = "http://localhost:5173"


def call(method, path, body=None, token=None, origin=ORIGIN):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("Origin", origin)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, dict(r.headers), json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()[:400]


# 1) login as an existing user (created earlier by _e2e_flow.py style)
stamp = "repro"
email = "repro-cors@example.com"
s, h, b = call("POST", "/auth/signup", {"email": email, "password": "Password123", "full_name": "Repro"})
if s != 200:
    s, h, b = call("POST", "/auth/login", {"email": email, "password": "Password123"})
token = b["data"]["access_token"]
print("login/signup status:", s, "acao:", h.get("access-control-allow-origin"))

print("")
print("--- GET /emissions/latest WITH Authorization + Origin (dashboard call) ---")
s, h, b = call("GET", "/emissions/latest", token=token)
print("status:", s)
print("acao:", h.get("access-control-allow-origin"))
print("body:", b if isinstance(b, str) else json.dumps(b)[:200])

print("")
print("--- GET /credits/summary WITH Authorization + Origin ---")
s, h, b = call("GET", "/credits/summary", token=token)
print("status:", s)
print("acao:", h.get("access-control-allow-origin"))
print("body:", b if isinstance(b, str) else json.dumps(b)[:200])

print("")
print("--- GET /health/database WITH Origin (dashboard call) ---")
s, h, b = call("GET", "/health/database")
print("status:", s)
print("acao:", h.get("access-control-allow-origin"))
print("body:", json.dumps(b)[:250])
