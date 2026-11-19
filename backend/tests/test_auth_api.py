"""Tests for health, authentication, authorization and profile endpoints."""

from __future__ import annotations

from app.core.security import create_token
from app.schemas.auth_schema import MIN_PASSWORD_LENGTH


def test_root_reports_service(client):
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert "Carbon Credit" in body["data"]["service"]


def test_health_never_leaks_configuration_values(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["data"]["status"] == "ok"
    assert body["data"]["configuration"]["supabase_configured"] is True
    assert body["data"]["configuration"]["missing_configuration"] == []
    assert "test-anon-key" not in response.text
    assert "test-secret-value" not in response.text


def test_health_database_reports_unreachable_without_crashing(client, monkeypatch):
    def boom(settings=None):
        raise RuntimeError("network down")

    monkeypatch.setattr("app.routes.health.ping", boom)
    response = client.get("/health/database")
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "error"


def test_health_database_ok(client, monkeypatch):
    monkeypatch.setattr(
        "app.routes.health.ping",
        lambda settings=None: {"table_probe_reachable": True, "table_probe_status": 200},
    )
    response = client.get("/health/database")
    body = response.json()
    assert body["data"]["status"] == "ok"
    assert body["data"]["reachable"] is True


def test_signup_rejects_invalid_email(client):
    response = client.post("/auth/signup", json={"email": "not-an-email", "password": "Password123"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_signup_rejects_weak_password(client):
    response = client.post("/auth/signup", json={"email": "a@b.com", "password": "short"})
    assert response.status_code == 422


def test_signup_then_me_then_logout(client):
    signup = client.post(
        "/auth/signup",
        json={"email": "farmer@example.com", "password": "Password123", "full_name": "Test Farmer"},
    )
    assert signup.status_code == 200, signup.text
    body = signup.json()
    assert body["success"] is True
    assert body["data"]["user"]["email"] == "farmer@example.com"
    assert body["data"]["access_token"]
    token = body["data"]["access_token"]

    # Token is a signed session token, not the raw Supabase access token.
    assert token.count(".") == 2
    assert token != body["data"]["user"]["id"]

    # Protected endpoint via Bearer header.
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200, me.text
    assert me.json()["data"]["user"]["email"] == "farmer@example.com"

    # Protected endpoint via the HttpOnly cookie alone.
    client.cookies.clear()
    login = client.post("/auth/login", json={"email": "farmer@example.com", "password": "Password123"})
    assert login.status_code == 200
    assert "carbon_access_token" in client.cookies
    me_cookie = client.get("/auth/me")
    assert me_cookie.status_code == 200

    logout = client.post("/auth/logout")
    assert logout.status_code == 200
    assert client.post("/auth/logout").json()["data"]["signed_out"] is True


def test_login_with_wrong_password_is_401(client):
    client.post("/auth/signup", json={"email": "b@b.com", "password": "Password123"})
    response = client.post("/auth/login", json={"email": "b@b.com", "password": "WrongPassword1"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_duplicate_signup_conflicts(client):
    payload = {"email": "dup@example.com", "password": "Password123"}
    assert client.post("/auth/signup", json=payload).status_code == 200
    assert client.post("/auth/signup", json=payload).status_code == 409


def test_protected_endpoint_requires_authentication(client):
    response = client.get("/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_tampered_token_is_rejected(client):
    forged = create_token({"sub": "user-1", "sat": "access-user-1"}, "wrong-secret", 60)
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_session"


def test_expired_token_is_rejected(client):
    expired = create_token(
        {"sub": "user-1", "sat": "access-user-1"},
        "test-secret-value-not-used-in-production",
        -10,
    )
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401


def test_revoked_upstream_session_is_rejected(client, fake_auth_store):
    signup = client.post("/auth/signup", json={"email": "c@c.com", "password": "Password123"})
    token = signup.json()["data"]["access_token"]
    # Revoke the upstream session for the user that was just created. Deriving
    # the id from the response keeps this test independent of the fake's id
    # format (which is now unique per run).
    user_id = signup.json()["data"]["user"]["id"]
    fake_auth_store.revoked.add(f"access-{user_id}")
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_profile_update_and_password_change(client):
    signup = client.post("/auth/signup", json={"email": "d@d.com", "password": "Password123"})
    token = signup.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    profile = client.get("/users/profile", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["data"]["profile"]["email"] == "d@d.com"

    updated = client.patch(
        "/users/profile",
        headers=headers,
        json={"full_name": "Updated Name", "district": "Pune", "province": "Maharashtra"},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["profile"]["full_name"] == "Updated Name"

    wrong = client.post(
        "/users/change-password",
        headers=headers,
        json={"current_password": "NotMyPassword1", "new_password": "NewPassword123"},
    )
    assert wrong.status_code == 401

    good = client.post(
        "/users/change-password",
        headers=headers,
        json={"current_password": "Password123", "new_password": "NewPassword123"},
    )
    assert good.status_code == 200

    old_login = client.post("/auth/login", json={"email": "d@d.com", "password": "Password123"})
    assert old_login.status_code == 401
    new_login = client.post("/auth/login", json={"email": "d@d.com", "password": "NewPassword123"})
    assert new_login.status_code == 200


def test_password_policy_requires_letter_and_digit(client):
    response = client.post("/auth/signup", json={"email": "e@e.com", "password": "abcdefgh"})
    assert response.status_code == 422
    response = client.post("/auth/signup", json={"email": "e@e.com", "password": "a" * MIN_PASSWORD_LENGTH})
    assert response.status_code == 422


def test_refresh_rotates_the_session(client):
    client.post("/auth/signup", json={"email": "f@f.com", "password": "Password123"})
    refresh_cookie = client.cookies.get("carbon_refresh_token")
    assert refresh_cookie

    response = client.post("/auth/refresh", json={"refresh_token": refresh_cookie})
    assert response.status_code == 200
    assert response.json()["data"]["access_token"]

    forged = create_token({"sub": "user-1", "srt": "refresh-user-1"}, "wrong-secret", 60)
    assert client.post("/auth/refresh", json={"refresh_token": forged}).status_code == 401


def test_cookie_auth_blocks_unknown_origin(client):
    client.post("/auth/signup", json={"email": "g@g.com", "password": "Password123"})
    response = client.post("/auth/logout", headers={"Origin": "https://evil.example.com"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_not_allowed"


def test_farmers_router_is_not_exposed(client):
    """The existing farmers table stays unpublished until its RLS policy is verified."""
    assert client.get("/farmers").status_code == 404
