"""Schema introspection for the seed engine (Source A: the real database).

The generator must never assume table or column names. This module reads the
*actual* schema of whichever database the application is configured to use and
exposes it so the generator can adapt.

Two backends are supported, matching ``app/services/supabase_client.py``:

* ``sqlite``  -> the bundled ``local_db`` store (read via ``PRAGMA table_info``).
* ``supabase``-> PostgREST (columns inferred from a probe row; no metadata RPC is
  assumed to be permitted).

Nothing here writes. It is pure inspection.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[2]

# Load the backend .env exactly like the application does, so the seed engine
# inspects the same database the running app would use. Without this,
# DATABASE_BACKEND/SQLITE_PATH are invisible when the script is run directly.
load_dotenv(BACKEND_ROOT / ".env")
load_dotenv()


@dataclass
class ColumnInfo:
    name: str
    type: str
    notnull: bool = False
    default: Optional[str] = None
    pk: bool = False
    #: JSON-encoded columns (the local store stores dict/list as TEXT).
    is_json: bool = False


@dataclass
class TableInfo:
    name: str
    columns: List[ColumnInfo] = field(default_factory=list)

    @property
    def column_names(self) -> List[str]:
        return [c.name for c in self.columns]

    def has(self, column: str) -> bool:
        return any(c.name == column for c in self.columns)

    def required(self) -> List[str]:
        """Columns that must be supplied for a valid insert.

        A column is required when it is NOT NULL, has no default, is not the
        auto-added primary key, and is not one of the surrogate columns the store
        fills in itself (``id``, ``created_at``, ``updated_at``).
        """
        auto = {"id", "created_at", "updated_at"}
        out = []
        for c in self.columns:
            if c.name in auto or c.pk:
                continue
            if c.notnull and c.default is None:
                out.append(c.name)
        return out


@dataclass
class Schema:
    backend: str
    tables: Dict[str, TableInfo] = field(default_factory=dict)

    def table(self, name: str) -> TableInfo:
        if name not in self.tables:
            raise KeyError(
                f"Table '{name}' does not exist in the {self.backend} database. "
                f"Known tables: {', '.join(sorted(self.tables))}"
            )
        return self.tables[name]

    def has_table(self, name: str) -> bool:
        return name in self.tables


# The JSON columns the local store serialises/deserialises, mirrored here so the
# generator can round-trip them. Read from ``local_db.JSON_COLUMNS`` when possible.
def _local_json_columns() -> Dict[str, tuple]:
    try:
        from app.services.local_db import JSON_COLUMNS  # type: ignore

        return dict(JSON_COLUMNS)
    except Exception:  # noqa: BLE001 - introspection must not fail the generator
        return {"emission_records": ("input", "result"), "auth_users": ("user_metadata", "app_metadata")}


def inspect_sqlite(path: Optional[str] = None) -> Schema:
    db_path = Path(path or os.getenv("SQLITE_PATH") or (BACKEND_ROOT / "local.db"))
    if not db_path.is_absolute():
        db_path = BACKEND_ROOT / db_path
    if not db_path.exists():
        raise FileNotFoundError(
            f"SQLite database not found at {db_path}. Start the backend once so "
            "init_db() creates it, or set SQLITE_PATH."
        )
    json_cols = _local_json_columns()
    conn = sqlite3.connect(str(db_path))
    try:
        names = [
            r[0]
            for r in conn.execute(
                "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
            )
        ]
        schema = Schema(backend="sqlite")
        for name in names:
            cols = []
            for row in conn.execute(f"pragma table_info({name})"):
                # row: cid, name, type, notnull, dflt_value, pk
                cname = row[1]
                cols.append(
                    ColumnInfo(
                        name=cname,
                        type=(row[2] or "").upper(),
                        notnull=bool(row[3]),
                        default=row[4],
                        pk=bool(row[5]),
                        is_json=cname in json_cols.get(name, ()),
                    )
                )
            schema.tables[name] = TableInfo(name=name, columns=cols)
        return schema
    finally:
        conn.close()


def inspect_supabase(limit: int = 1) -> Schema:  # pragma: no cover - needs network
    """Infer columns from a probe row per known table via PostgREST.

    No ``information_schema`` access is assumed (the anon key cannot read it in
    this project). Types are therefore unknown (``TEXT``) and only presence is
    reported; the generator relies on the API schemas for type/validation.
    """
    from app.services.supabase_client import get_admin_client

    known = [
        "auth_users",
        "emission_records",
        "credit_transactions",
        "wallets",
        "grace_periods",
        "challenges",
        "marketplace_listings",
    ]
    sb = get_admin_client()
    schema = Schema(backend="supabase")
    for name in known:
        try:
            rows = sb.table(name).select("*").limit(limit).execute().data or []
        except Exception:  # noqa: BLE001 - table may not exist / not readable
            continue
        cols: List[ColumnInfo] = []
        if rows:
            cols = [ColumnInfo(name=k, type="") for k in rows[0]]
        schema.tables[name] = TableInfo(name=name, columns=cols)
    return schema


def current_backend() -> str:
    return os.getenv("DATABASE_BACKEND", "supabase").strip().lower()


def inspect() -> Schema:
    """Inspect whichever database the app is configured to use."""
    if current_backend() == "sqlite":
        return inspect_sqlite()
    return inspect_supabase()


def describe(schema: Schema) -> str:
    lines = [f"Database backend: {schema.backend}"]
    for name in sorted(schema.tables):
        t = schema.tables[name]
        cols = ", ".join(f"{c.name}:{c.type or '?'}" for c in t.columns)
        lines.append(f"  {name} ({cols})")
    return "\n".join(lines)
