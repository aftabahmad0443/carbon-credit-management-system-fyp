"""Send a real CORS preflight (OPTIONS) exactly as the browser does, and a GET."""
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def preflight(path, origin):
    req = urllib.request.Request(BASE + path, method="OPTIONS")
    req.add_header("Origin", origin)
    req.add_header("Access-Control-Request-Method", "GET")
    req.add_header("Access-Control-Request-Headers", "authorization,content-type")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, dict(r.headers), r.read().decode()[:200]
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()[:200]


def get(path, origin):
    req = urllib.request.Request(BASE + path)
    req.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers)


for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
    print("=" * 70)
    print("ORIGIN:", origin)
    print("-- preflight OPTIONS /emissions/latest --")
    status, hdrs, body = preflight("/emissions/latest", origin)
    print("status:", status)
    print("access-control-allow-origin:", hdrs.get("access-control-allow-origin"))
    print("access-control-allow-methods:", hdrs.get("access-control-allow-methods"))
    print("access-control-allow-headers:", hdrs.get("access-control-allow-headers"))
    print("-- GET /health (public) --")
    status, hdrs = get("/health", origin)
    print("status:", status, "acao:", hdrs.get("access-control-allow-origin"))
