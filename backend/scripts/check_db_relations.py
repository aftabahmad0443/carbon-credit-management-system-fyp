"""Database integrity checker (read-only).

Verifies the relationships the application relies on, using the real schema. The
SQLite stand-in declares no foreign keys, so these checks are what actually
protects data integrity. Nothing is modified.

Usage (from ``backend/``):

    python scripts/check_db_relations.py
    python scripts/check_db_relations.py --json
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from scripts.seed.schema import current_backend, inspect, inspect_sqlite  # noqa: E402

# (child table, child fk column, parent table, parent key, label)
RELATIONSHIPS = [
    ("emission_records", "user_id", "auth_users", "id", "emission record -> owner"),
    ("credit_transactions", "user_id", "auth_users", "id", "credit ledger -> owner"),
    ("challenges", "user_id", "auth_users", "id", "challenge -> owner"),
    ("grace_periods", "user_id", "auth_users", "id", "grace period -> owner"),
    ("wallets", "user_id", "auth_users", "id", "wallet -> owner"),
    ("marketplace_listings", "seller_id", "auth_users", "id", "listing -> seller"),
    ("sessions", "user_id", "auth_users", "id", "session -> owner"),
]


def _db_path() -> Path:
    import os

    p = Path(os.getenv("SQLITE_PATH") or (BACKEND_ROOT / "local.db"))
    return p if p.is_absolute() else BACKEND_ROOT / p


def check_sqlite() -> dict:
    path = _db_path()
    result: dict = {"backend": "sqlite", "database": str(path), "checks": [], "passed": 0, "failed": 0}
    if not path.exists():
        result["checks"].append({"name": "database exists", "ok": False, "detail": "file not found"})
        result["failed"] += 1
        return result

    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
        for child, ccol, parent, pcol, label in RELATIONSHIPS:
            if child not in tables or parent not in tables:
                result["checks"].append({"name": label, "ok": True, "detail": "skipped (table absent)"})
                result["passed"] += 1
                continue
            n = conn.execute(
                f"select count(*) from {child} c left join {parent} p on p.{pcol} = c.{ccol} "
                f"where c.{ccol} is not null and p.{pcol} is null"
            ).fetchone()[0]
            ok = n == 0
            result["checks"].append({"name": label, "ok": ok, "detail": f"{n} orphan row(s)"})
            result["passed" if ok else "failed"] += 1

        # Duplicate logical records: same user+kind+created_at+input in emission_records.
        if "emission_records" in tables:
            dup = conn.execute(
                "select count(*) from (select user_id, kind, created_at, input, count(*) n "
                "from emission_records group by user_id, kind, created_at, input having n > 1)"
            ).fetchone()[0]
            ok = dup == 0
            result["checks"].append(
                {"name": "no duplicate emission_records", "ok": ok, "detail": f"{dup} duplicated group(s)"}
            )
            result["passed" if ok else "failed"] += 1

        # A demo user must not share its email with a non-demo account.
        if {"auth_users"} <= tables:
            dup_email = conn.execute(
                "select count(*) from (select email from auth_users group by email having count(*) > 1)"
            ).fetchone()[0]
            ok = dup_email == 0
            result["checks"].append(
                {"name": "unique user emails", "ok": ok, "detail": f"{dup_email} duplicate email(s)"}
            )
            result["passed" if ok else "failed"] += 1

        # Reporting sanity: JSON columns must parse.
        bad_json = 0
        for row in conn.execute("select input, result from emission_records"):
            for col in ("input", "result"):
                try:
                    json.loads(row[col])
                except Exception:  # noqa: BLE001
                    bad_json += 1
        ok = bad_json == 0
        result["checks"].append(
            {"name": "emission_records JSON parses", "ok": ok, "detail": f"{bad_json} malformed value(s)"}
        )
        result["passed" if ok else "failed"] += 1
    finally:
        conn.close()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only database relationship checks.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if current_backend() != "sqlite":
        print(
            f"NOTE: DATABASE_BACKEND={current_backend()}. This checker inspects the local SQLite "
            "store only. Set DATABASE_BACKEND=sqlite (as backend/.env does) to use it.",
            file=sys.stderr,
        )
        return 2

    result = check_sqlite()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Database: {result['database']}")
        for c in result["checks"]:
            print(f"  {'PASS' if c['ok'] else 'FAIL'}  {c['name']}  ({c['detail']})")
        print(f"\n{result['passed']} passed, {result['failed']} failed")
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
