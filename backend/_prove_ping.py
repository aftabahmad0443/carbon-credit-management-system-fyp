"""Prove the root cause of the failing /health/database response."""
import os

os.environ.setdefault("DATABASE_BACKEND", "sqlite")

from app.services.supabase_client import _use_local_db, ping, create_supabase_client
from app.core.config import get_settings

print("DATABASE_BACKEND env:", os.environ.get("DATABASE_BACKEND"))
print("_use_local_db():", _use_local_db())

s = get_settings()
print("SUPABASE_URL:", s.supabase_url)
print("builds local client:", type(create_supabase_client()).__name__)

print("")
print("--- calling ping() (this is what /health/database uses) ---")
try:
    print(ping())
except Exception as e:
    print("ping() raised:", type(e).__name__, "->", e)
