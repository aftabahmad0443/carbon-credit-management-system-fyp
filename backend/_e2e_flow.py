"""Reproduce the exact frontend flow against a running backend.

Mirrors frontend/src/services/api.js: login -> store token -> authenticated
dashboard requests with `Authorization: Bearer <token>`.
"""
import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def call(method, path, body=None, token=None, origin=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if origin:
        req.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


stamp = str(int(time.time() * 1000))
email = f"flowcheck-{stamp}@example.com"
pwd = "Password123"

print("=== STEP 1: SIGNUP ===")
s, b = call("POST", "/auth/signup", {"email": email, "password": pwd, "full_name": "Flow Check"})
print("status:", s)
print("body:", json.dumps(b, indent=2)[:600])

print("\n=== STEP 2: LOGIN (frontend LoginPage -> AuthContext.login) ===")
s, b = call("POST", "/auth/login", {"email": email, "password": pwd})
print("status:", s)
print("response keys:", list(b.get("data", {}).keys()) if isinstance(b, dict) else b)
token = (b.get("data") or {}).get("access_token")
print("access_token present:", bool(token))
print("token prefix:", (token or "")[:40])

print("\n=== STEP 3: FIRST AUTHENTICATED REQUEST AFTER LOGIN ===")

print("\n--- 3a. GET /auth/me (AuthContext.loadSession on reload) ---")
s, b = call("GET", "/auth/me", token=token)
print("status:", s)
print("body:", json.dumps(b, indent=2)[:500])

print("\n--- 3b. GET /health/database (DashboardPage database status) ---")
s, b = call("GET", "/health/database", token=token)
print("status:", s)
print("body:", json.dumps(b, indent=2)[:400])

print("\n--- 3c. GET /emissions/latest (DashboardPage latest emissions) ---")
s, b = call("GET", "/emissions/latest", token=token)
print("status:", s)
print("body:", json.dumps(b, indent=2)[:400])

print("\n--- 3d. GET /credits/summary (DashboardPage credits card) ---")
s, b = call("GET", "/credits/summary", token=token)
print("status:", s)
print("body:", json.dumps(b, indent=2)[:600])

print("\n=== STEP 4: RELOAD (same token, no cookie jar) ===")
s, b = call("GET", "/auth/me", token=token)
email_back = (b.get("data") or {}).get("user", {}).get("email") if isinstance(b, dict) else b
print("status:", s, "->", email_back)

print("\n=== STEP 4: RELOAD (same token, no cookie jar) ===")
s, b = call("GET", "/auth/me", token=token)
print("status:", s, "->", (b.get("data") or {}).get("user", {}).get("email") if isinstance(b, dict) else b)
