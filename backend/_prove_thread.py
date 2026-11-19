"""Reproduce the SQLite cross-thread failure that makes dashboard endpoints 500.

FastAPI runs sync endpoints in a thread pool; each request can land on a
different worker thread. LocalSupabaseClient creates its sqlite3 connection in
__init__ (the thread that built it) and then uses it from whatever thread the
endpoint runs on.
"""
import os

os.environ["DATABASE_BACKEND"] = "sqlite"

from concurrent.futures import ThreadPoolExecutor

from app.services.local_db import LocalSupabaseClient, init_db

init_db()

# One client, exactly as `get_current_user` builds it, then used from another thread.
client = LocalSupabaseClient("local-whatever")

print("built LocalSupabaseClient in main thread")


def use_from_worker():
    try:
        client.table("emission_records").select("*").limit(1).execute()
        return "OK"
    except Exception as e:
        return f"{type(e).__name__}: {e}"


with ThreadPoolExecutor(max_workers=4) as ex:
    results = list(ex.map(lambda _: use_from_worker(), range(4)))

for i, r in enumerate(results):
    print(f"worker {i}: {r}")
