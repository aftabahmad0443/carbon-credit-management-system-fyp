"""Shared test fixtures.

Supabase is never called by the unit tests: ``create_supabase_client`` is
replaced with an in-memory fake so registration, login and protected routes can
be exercised without touching the real project or creating real accounts.
"""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Configuration must exist before app.core.config is imported.
os.environ.setdefault("SUPABASE_URL", "https://test-project.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "test-anon-key")
os.environ.setdefault("JWT_SECRET", "test-secret-value-not-used-in-production")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173")
os.environ.setdefault("LOG_LEVEL", "WARNING")

# Exercise real persistence through the bundled SQLite PostgREST stand-in, but in
# a throwaway database file so no developer's local.db is touched or polluted.
_TEST_DB = Path(tempfile.gettempdir()) / "carbon_test_local.db"
os.environ.setdefault("DATABASE_BACKEND", "sqlite")
os.environ["SQLITE_PATH"] = str(_TEST_DB)
if _TEST_DB.exists():
    _TEST_DB.unlink()


@dataclass
class FakeSession:
    access_token: str
    refresh_token: str
    expires_in: int = 3600


@dataclass
class FakeUser:
    id: str
    email: str
    user_metadata: Dict[str, Any] = field(default_factory=dict)
    app_metadata: Dict[str, Any] = field(default_factory=dict)
    email_confirmed_at: str = "2026-01-01T00:00:00Z"
    created_at: str = "2026-01-01T00:00:00Z"
    last_sign_in_at: str = "2026-01-01T00:00:00Z"


@dataclass
class FakeAuthResponse:
    user: Optional[FakeUser]
    session: Optional[FakeSession]


class FakeAuthApiError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class FakeAuthAdmin:
    """Minimal in-memory stand-in for ``supabase.auth``."""

    def __init__(self, store: "FakeAuthStore") -> None:
        self._store = store

    def sign_up(self, credentials: Dict[str, Any]) -> FakeAuthResponse:
        email = credentials["email"].lower()
        password = credentials["password"]
        if email in self._store.users:
            raise FakeAuthApiError("User already registered", 422)
        if len(password) < 8:
            raise FakeAuthApiError("Password should be at least 8 characters", 422)
        user = FakeUser(id=f"user-{self._store.run_id}-{len(self._store.users) + 1}", email=email)
        user.user_metadata = dict((credentials.get("options") or {}).get("data") or {})
        self._store.users[email] = (user, password)
        session = FakeSession(access_token=f"access-{user.id}", refresh_token=f"refresh-{user.id}")
        return FakeAuthResponse(user=user, session=session)

    def sign_in_with_password(self, credentials: Dict[str, Any]) -> FakeAuthResponse:
        email = credentials["email"].lower()
        password = credentials["password"]
        record = self._store.users.get(email)
        if not record or record[1] != password:
            raise FakeAuthApiError("Invalid login credentials", 400)
        user = record[0]
        session = FakeSession(access_token=f"access-{user.id}", refresh_token=f"refresh-{user.id}")
        return FakeAuthResponse(user=user, session=session)

    def refresh_session(self, refresh_token: str) -> FakeAuthResponse:
        for user, _ in self._store.users.values():
            if refresh_token == f"refresh-{user.id}":
                return FakeAuthResponse(
                    user=user,
                    session=FakeSession(access_token=f"access-{user.id}", refresh_token=refresh_token),
                )
        raise FakeAuthApiError("Invalid Refresh Token", 400)

    def get_user(self, jwt: str) -> FakeAuthResponse:
        if jwt in self._store.revoked:
            raise FakeAuthApiError("Invalid token", 401)
        for user, _ in self._store.users.values():
            if jwt == f"access-{user.id}":
                return FakeAuthResponse(user=user, session=None)
        raise FakeAuthApiError("Invalid token", 401)

    def update_user(self, attributes: Dict[str, Any]) -> FakeAuthResponse:
        token = self._headers.get("Authorization", "") or self._store.current_token
        for user, password in self._store.users.values():
            if token == f"Bearer access-{user.id}":
                if "data" in attributes:
                    user.user_metadata = dict(attributes["data"])
                if "password" in attributes:
                    self._store.users[user.email] = (user, attributes["password"])
                return FakeAuthResponse(user=user, session=None)
        raise FakeAuthApiError("Not authenticated", 401)

    def sign_out(self) -> None:
        token = self._headers.get("Authorization", "")
        self._store.revoked.add(token.replace("Bearer ", ""))


class FakeSupabaseClient:
    def __init__(self, store: "FakeAuthStore", access_token: Optional[str] = None) -> None:
        self._store = store
        self.auth = FakeAuthAdmin(store)
        self.auth._headers = {"Authorization": f"Bearer {access_token}"} if access_token else {}
        # A real SQLite-backed PostgREST surface so persistence tests exercise the
        # same store the app uses when DATABASE_BACKEND=sqlite, rather than a mock
        # that would let a broken insert pass unnoticed.
        from app.services.local_db import LocalSupabaseClient

        self._db = LocalSupabaseClient(access_token)

    def table(self, name: str):
        return self._db.table(name)

    class _Postgrest:
        def auth(self, token: str) -> None:
            return None

    postgrest = _Postgrest()


@dataclass
class FakeAuthStore:
    users: Dict[str, Any] = field(default_factory=dict)
    revoked: set = field(default_factory=set)
    current_token: str = ""
    #: Unique per test-session so a ledger/challenge row left in the throwaway
    #: SQLite file by a PREVIOUS pytest process can never attach to a user
    #: created in this run. Without this, fake ids like ``user-1`` were reused
    #: across runs and stale `credit_transactions` made balance assertions flaky.
    run_id: str = field(default_factory=lambda: __import__("uuid").uuid4().hex[:8])


@pytest.fixture()
def fake_auth_store(monkeypatch: pytest.MonkeyPatch) -> FakeAuthStore:
    store = FakeAuthStore()

    def fake_create_client(access_token: Optional[str] = None, settings: Any = None) -> FakeSupabaseClient:
        return FakeSupabaseClient(store, access_token)

    monkeypatch.setattr("app.services.supabase_client.create_supabase_client", fake_create_client)
    monkeypatch.setattr("app.services.auth_service.create_supabase_client", fake_create_client)
    monkeypatch.setattr("app.dependencies.create_supabase_client", fake_create_client)
    return store


@pytest.fixture()
def client(fake_auth_store: FakeAuthStore):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
