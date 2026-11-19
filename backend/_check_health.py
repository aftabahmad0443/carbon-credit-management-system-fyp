"""Pinpoint why /health/database reports 'unreachable' under DATABASE_BACKEND=sqlite."""
import json
import urllib.request

BASE = "http://127.0.0.1:8000"


def get(path, token=None):
    req = urllib.request.Request(BASE + path)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, json.loads(r.read().decode())


print("=== /health ===")
s, b = get("/health")
print("status:", s)
print(json.dumps(b, indent=2))

print("")
print("=== /health/database ===")
s, b = get("/health/database")
print("status:", s)
print(json.dumps(b, indent=2))
