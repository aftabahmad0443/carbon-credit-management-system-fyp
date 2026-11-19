"""Local SQLite fallback for Supabase (auth + PostgREST-style tables).

Why this exists
---------------
The Supabase project referenced in ``backend/.env`` no longer resolves in DNS
(``lvmvoowsgzevznsuccac.supabase.co`` -> "DNS name does not exist"), so every
signup/login returned HTTP 502 and nothing downstream could be tested.

This module is a *drop-in* replacement that mirrors the small slice of the
Supabase SDK the app actually uses:

* ``client.auth.sign_up / sign_in_with_password / refresh_session / get_user``
  ``update_user / sign_out``
* ``client.table(name).select(...).eq(...).order(...).limit(...).execute()``
  and ``insert / update / upsert``

It is activated only when ``DATABASE_BACKEND=sqlite`` (see ``.env``), so the
real Supabase path stays intact for when the project is restored.

Passwords are hashed with PBKDF2-HMAC-SHA256 (never stored in clear). Tokens are
opaque random strings. This is a local prototype store, not a production IdP.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(os.getenv("SQLITE_PATH") or (Path(__file__).resolve().parent.parent / "local.db"))
PBKDF2_ROUNDS = 120_000


# ---------------------------------------------------------------------------
# Storage helpers
# ---------------------------------------------------------------------------
def _connect() -> sqlite3.Connection:
    # FastAPI runs sync endpoints in a worker-thread pool, and each request may
    # land on a different thread than the one that built the LocalSupabaseClient.
    # sqlite3 refuses cross-thread use by default, so `check_same_thread=False`
    # is required here; a connection is still only used by one request at a time.
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ROUNDS)
    return f"{salt}${digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return secrets.compare_digest(_hash_password(password, salt), stored)


def init_db() -> None:
    """Create the auth + application tables if they do not exist."""
    with _connect() as conn:
        conn.executescript(
            """
            create table if not exists auth_users (
              id text primary key,
              email text unique not null,
              password text not null,
              user_metadata text not null default '{}',
              app_metadata text not null default '{}',
              email_confirmed_at text,
              created_at text not null,
              last_sign_in_at text
            );

            create table if not exists sessions (
              access_token text primary key,
              refresh_token text unique not null,
              user_id text not null,
              revoked integer not null default 0,
              created_at text not null
            );

            create table if not exists emission_records (
              id text primary key,
              user_id text not null,
              kind text not null,
              input text not null,
              result text not null,
              created_at text not null
            );

            create table if not exists credit_transactions (
              id text primary key,
              user_id text not null,
              tx_type text not null,
              amount real not null default 0,
              band text,
              tx_hash text,
              network text,
              contract_address text,
              tx_status text default 'confirmed',
              note text,
              created_at text not null
            );

            create table if not exists wallets (
              user_id text primary key,
              address text not null,
              updated_at text not null
            );

            create table if not exists grace_periods (
              id text primary key,
              user_id text not null,
              penalty real not null,
              deadline text not null,
              status text not null default 'active',
              created_at text not null
            );

            create table if not exists challenges (
              id text primary key,
              user_id text not null,
              title text not null,
              description text,
              status text not null default 'open',
              created_at text not null
            );

            create table if not exists marketplace_listings (
              id text primary key,
              seller_id text not null,
              amount real not null,
              price_per_credit real not null,
              status text not null default 'open',
              tx_hash text,
              network text,
              contract_address text,
              created_at text not null
            );
            """
        )


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def _row_to_dict(row: sqlite3.Row, json_cols: tuple[str, ...] = ()) -> dict:
    data = dict(row)
    for col in json_cols:
        if col in data and isinstance(data[col], str):
            try:
                data[col] = json.loads(data[col])
            except (ValueError, TypeError):
                pass
    return data


JSON_COLUMNS = {
    "emission_records": ("input", "result"),
    "auth_users": ("user_metadata", "app_metadata"),
}


# ---------------------------------------------------------------------------
# PostgREST-style query builder
# ---------------------------------------------------------------------------
class _Query:
    def __init__(self, conn: sqlite3.Connection, table: str) -> None:
        self._conn = conn
        self._table = table
        self._filters: List[tuple[str, Any]] = []
        self._order: Optional[tuple[str, bool]] = None
        self._limit: Optional[int] = None
        self._action = "select"
        self._payload: Any = None
        self._single = False

    # -- filters -----------------------------------------------------------
    def select(self, *_columns: str, **_kw: Any) -> "_Query":
        if self._action == "select":
            self._action = "select"
        return self

    def eq(self, column: str, value: Any) -> "_Query":
        self._filters.append((column, value))
        return self

    def order(self, column: str, desc: bool = False) -> "_Query":
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> "_Query":
        self._limit = count
        return self

    def insert(self, payload: Any) -> "_Query":
        self._action = "insert"
        self._payload = payload
        return self

    def update(self, payload: Dict[str, Any]) -> "_Query":
        self._action = "update"
        self._payload = payload
        return self

    def upsert(self, payload: Any) -> "_Query":
        self._action = "upsert"
        self._payload = payload
        return self

    def _where(self) -> tuple[str, list]:
        if not self._filters:
            return "", []
        clause = " and ".join(f"{col} = ?" for col, _ in self._filters)
        return f" where {clause}", [v for _, v in self._filters]

    def execute(self) -> "_Result":
        json_cols = JSON_COLUMNS.get(self._table, ())
        if self._action == "insert":
            rows = self._payload if isinstance(self._payload, list) else [self._payload]
            out = [self._insert_one(r) for r in rows]
            return _Result(out)

        if self._action == "upsert":
            row = self._payload if isinstance(self._payload, dict) else self._payload[0]
            self._upsert_one(row)
            return _Result([dict(row)])

        if self._action == "update":
            clause, params = self._where()
            sets = ", ".join(f"{k} = ?" for k in self._payload)
            cur = self._conn.execute(
                f"update {self._table} set {sets}{clause}",
                [*self._payload.values(), *params],
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return _Result([])
            # Return the rows that were just updated. Re-querying with the
            # original filter (e.g. `status = open`) would return nothing once
            # the update changed that column, breaking compare-and-swap claims.
            if self._filters:
                col, value = self._filters[0]
                new_value = self._payload.get(col, value)
                rows = self._conn.execute(
                    f"select * from {self._table} where {col} = ?", (new_value,)
                ).fetchall()
                return _Result([_row_to_dict(r, json_cols) for r in rows])
            return _Result([])

        return self._select(json_cols)

    def _select(self, json_cols: tuple[str, ...]) -> "_Result":
        clause, params = self._where()
        sql = f"select * from {self._table}{clause}"
        if self._order:
            col, desc = self._order
            sql += f" order by {col} {'desc' if desc else 'asc'}"
        if self._limit:
            sql += f" limit {int(self._limit)}"
        rows = self._conn.execute(sql, params).fetchall()
        return _Result([_row_to_dict(r, json_cols) for r in rows])

    def _columns(self) -> set[str]:
        rows = self._conn.execute(f"pragma table_info({self._table})").fetchall()
        return {r[1] for r in rows}

    def _insert_one(self, row: Dict[str, Any]) -> dict:
        row = dict(row)
        cols_available = self._columns()
        # Only add surrogate columns the table actually has: `wallets` is keyed
        # by user_id and has no `id` column.
        if "id" in cols_available:
            row.setdefault("id", str(uuid.uuid4()))
        if "created_at" in cols_available:
            row.setdefault("created_at", _now())
        if "updated_at" in cols_available:
            row.setdefault("updated_at", _now())
        for col, value in list(row.items()):
            if isinstance(value, (dict, list)):
                row[col] = json.dumps(value)
        cols = ", ".join(row)
        marks = ", ".join("?" for _ in row)
        self._conn.execute(f"insert into {self._table} ({cols}) values ({marks})", list(row.values()))
        self._conn.commit()
        return row

    def _upsert_one(self, row: Dict[str, Any]) -> None:
        keys = list(row)
        clause = " and ".join(f"{k} = ?" for k in keys[:1])
        existing = self._conn.execute(
            f"select 1 from {self._table} where {clause}", [row[keys[0]]]
        ).fetchone()
        if existing:
            sets = ", ".join(f"{k} = ?" for k in keys)
            self._conn.execute(
                f"update {self._table} set {sets} where {clause}",
                [*row.values(), row[keys[0]]],
            )
        else:
            self._insert_one(row)
        self._conn.commit()


@dataclass
class _Result:
    data: List[dict]


class _Table:
    def __init__(self, conn: sqlite3.Connection, name: str) -> None:
        self._conn = conn
        self._name = name

    def select(self, *_cols: str, **_kw: Any) -> _Query:
        return _Query(self._conn, self._name).select()

    def insert(self, payload: Any) -> _Query:
        return _Query(self._conn, self._name).insert(payload)

    def update(self, payload: Dict[str, Any]) -> _Query:
        return _Query(self._conn, self._name).update(payload)

    def upsert(self, payload: Any) -> _Query:
        return _Query(self._conn, self._name).upsert(payload)


# ---------------------------------------------------------------------------
# Auth surface (mirrors supabase_auth)
# ---------------------------------------------------------------------------
@dataclass
class LocalUser:
    id: str
    email: str
    user_metadata: Dict[str, Any]
    app_metadata: Dict[str, Any]
    email_confirmed_at: Optional[str]
    created_at: str
    last_sign_in_at: Optional[str]


@dataclass
class LocalSession:
    access_token: str
    refresh_token: str
    expires_in: int = 3600


@dataclass
class LocalAuthResponse:
    user: Optional[LocalUser]
    session: Optional[LocalSession]


class LocalAuthError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class _LocalAuth:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._headers: Dict[str, str] = {}
        self._current_token: Optional[str] = None

    # -- session bookkeeping ----------------------------------------------
    def set_session(self, access_token: str, refresh_token: str = "") -> None:
        self._current_token = access_token
        self._headers["Authorization"] = f"Bearer {access_token}"

    def _user_from_row(self, row: sqlite3.Row) -> LocalUser:
        return LocalUser(
            id=row["id"],
            email=row["email"],
            user_metadata=json.loads(row["user_metadata"] or "{}"),
            app_metadata=json.loads(row["app_metadata"] or "{}"),
            email_confirmed_at=row["email_confirmed_at"],
            created_at=row["created_at"],
            last_sign_in_at=row["last_sign_in_at"],
        )

    def _issue(self, user_id: str) -> LocalSession:
        access = f"local-{secrets.token_urlsafe(24)}"
        refresh = f"localr-{secrets.token_urlsafe(24)}"
        self._conn.execute(
            "insert into sessions (access_token, refresh_token, user_id, created_at) values (?,?,?,?)",
            (access, refresh, user_id, _now()),
        )
        self._conn.commit()
        return LocalSession(access_token=access, refresh_token=refresh)

    def _token_user(self) -> LocalUser:
        token = (self._headers.get("Authorization", "") or "").replace("Bearer ", "")
        if not token:
            raise LocalAuthError("Not authenticated", 401)
        row = self._conn.execute(
            "select u.* from sessions s join auth_users u on u.id = s.user_id "
            "where s.access_token = ? and s.revoked = 0",
            (token,),
        ).fetchone()
        if not row:
            raise LocalAuthError("Invalid token", 401)
        return self._user_from_row(row)

    # -- API ---------------------------------------------------------------
    def sign_up(self, credentials: Dict[str, Any]) -> LocalAuthResponse:
        email = credentials["email"].lower().strip()
        password = credentials["password"]
        existing = self._conn.execute("select 1 from auth_users where email = ?", (email,)).fetchone()
        if existing:
            raise LocalAuthError("User already registered", 422)
        if len(password) < 8:
            raise LocalAuthError("Password should be at least 8 characters", 422)

        metadata = dict((credentials.get("options") or {}).get("data") or {})
        uid = str(uuid.uuid4())
        self._conn.execute(
            "insert into auth_users (id, email, password, user_metadata, email_confirmed_at, created_at) "
            "values (?,?,?,?,?,?)",
            (uid, email, _hash_password(password), json.dumps(metadata), _now(), _now()),
        )
        self._conn.commit()
        row = self._conn.execute("select * from auth_users where id = ?", (uid,)).fetchone()
        return LocalAuthResponse(user=self._user_from_row(row), session=self._issue(uid))

    def sign_in_with_password(self, credentials: Dict[str, Any]) -> LocalAuthResponse:
        email = credentials["email"].lower().strip()
        row = self._conn.execute("select * from auth_users where email = ?", (email,)).fetchone()
        if not row or not _verify_password(credentials["password"], row["password"]):
            raise LocalAuthError("Invalid login credentials", 400)
        self._conn.execute("update auth_users set last_sign_in_at = ? where id = ?", (_now(), row["id"]))
        self._conn.commit()
        return LocalAuthResponse(user=self._user_from_row(row), session=self._issue(row["id"]))

    def refresh_session(self, refresh_token: str) -> LocalAuthResponse:
        row = self._conn.execute(
            "select s.user_id, u.* from sessions s join auth_users u on u.id = s.user_id "
            "where s.refresh_token = ? and s.revoked = 0",
            (refresh_token,),
        ).fetchone()
        if not row:
            raise LocalAuthError("Invalid Refresh Token", 400)
        self._conn.execute("update sessions set revoked = 1 where refresh_token = ?", (refresh_token,))
        self._conn.commit()
        return LocalAuthResponse(user=self._user_from_row(row), session=self._issue(row["user_id"]))

    def get_user(self, jwt: Optional[str] = None) -> LocalAuthResponse:
        token = jwt or self._current_token
        row = self._conn.execute(
            "select u.* from sessions s join auth_users u on u.id = s.user_id "
            "where s.access_token = ? and s.revoked = 0",
            (token,),
        ).fetchone()
        if not row:
            raise LocalAuthError("Invalid token", 401)
        return LocalAuthResponse(user=self._user_from_row(row), session=None)

    def update_user(self, attributes: Dict[str, Any]) -> LocalAuthResponse:
        user = self._token_user()
        if "data" in attributes:
            self._conn.execute(
                "update auth_users set user_metadata = ? where id = ?",
                (json.dumps(attributes["data"]), user.id),
            )
        if "password" in attributes:
            self._conn.execute(
                "update auth_users set password = ? where id = ?",
                (_hash_password(attributes["password"]), user.id),
            )
        self._conn.commit()
        row = self._conn.execute("select * from auth_users where id = ?", (user.id,)).fetchone()
        return LocalAuthResponse(user=self._user_from_row(row), session=None)

    def sign_out(self) -> None:
        token = self._current_token or (self._headers.get("Authorization", "") or "").replace("Bearer ", "")
        if token:
            self._conn.execute("update sessions set revoked = 1 where access_token = ?", (token,))
            self._conn.commit()


class _Postgrest:
    def __init__(self) -> None:
        self._token: Optional[str] = None

    def auth(self, token: str) -> None:
        self._token = token


class LocalSupabaseClient:
    """Drop-in stand-in for ``supabase.Client`` backed by SQLite."""

    def __init__(self, access_token: Optional[str] = None) -> None:
        init_db()
        self._conn = _connect()
        self.auth = _LocalAuth(self._conn)
        self.postgrest = _Postgrest()
        if access_token:
            self.auth.set_session(access_token)

    def table(self, name: str) -> _Table:
        return _Table(self._conn, name)