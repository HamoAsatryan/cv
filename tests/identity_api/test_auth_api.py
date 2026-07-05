"""Authentication endpoint tests (register / login / refresh / logout)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.identity_api.conftest import auth_headers, login, register


def test_register_returns_profile_without_password(client: TestClient) -> None:
    body = register(client, email="a@b.com")
    assert body["email"] == "a@b.com"
    assert "hashed_password" not in body
    assert "password" not in body
    assert body["status"] == "active"


def test_register_duplicate_is_conflict(client: TestClient) -> None:
    register(client, email="a@b.com")
    response = client.post(
        "/auth/register", json={"email": "a@b.com", "password": "password123"}
    )
    assert response.status_code == 409


def test_register_invalid_email_is_422(client: TestClient) -> None:
    response = client.post(
        "/auth/register", json={"email": "not-an-email", "password": "password123"}
    )
    assert response.status_code == 422


def test_register_short_password_is_422(client: TestClient) -> None:
    response = client.post(
        "/auth/register", json={"email": "a@b.com", "password": "short"}
    )
    assert response.status_code == 422


def test_login_success_and_failure(client: TestClient) -> None:
    register(client, email="a@b.com")
    tokens = login(client, email="a@b.com")
    assert tokens["token_type"] == "bearer"
    assert tokens["access_token"] and tokens["refresh_token"]

    bad = client.post(
        "/auth/login", json={"email": "a@b.com", "password": "wrong"}
    )
    assert bad.status_code == 401


def test_refresh_rotates_and_old_token_rejected(client: TestClient) -> None:
    register(client, email="a@b.com")
    tokens = login(client, email="a@b.com")
    refreshed = client.post(
        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    reused = client.post(
        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert reused.status_code == 401


def test_logout_revokes_refresh_token(client: TestClient) -> None:
    register(client, email="a@b.com")
    tokens = login(client, email="a@b.com")
    logout = client.post(
        "/auth/logout", json={"refresh_token": tokens["refresh_token"]}
    )
    assert logout.status_code == 204
    reused = client.post(
        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert reused.status_code == 401


def test_protected_route_requires_token(client: TestClient) -> None:
    assert client.get("/users/me").status_code == 401
    assert (
        client.get("/users/me", headers=auth_headers("garbage")).status_code
        == 401
    )
