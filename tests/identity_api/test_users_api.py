"""User endpoint tests (/users/me and password change)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.identity_api.conftest import login, register_and_login


def test_get_me(client: TestClient) -> None:
    _, headers = register_and_login(client, email="a@b.com")
    response = client.get("/users/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["email"] == "a@b.com"


def test_update_me(client: TestClient) -> None:
    _, headers = register_and_login(client, email="a@b.com")
    response = client.patch(
        "/users/me", json={"full_name": "Renamed"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["full_name"] == "Renamed"


def test_change_password_flow(client: TestClient) -> None:
    _, headers = register_and_login(client, email="a@b.com")
    changed = client.post(
        "/users/me/password",
        json={"current_password": "password123", "new_password": "newpass456"},
        headers=headers,
    )
    assert changed.status_code == 204

    # Old password rejected, new one works.
    old = client.post(
        "/auth/login", json={"email": "a@b.com", "password": "password123"}
    )
    assert old.status_code == 401
    tokens = login(client, email="a@b.com", password="newpass456")
    assert tokens["access_token"]


def test_change_password_wrong_current_is_401(client: TestClient) -> None:
    _, headers = register_and_login(client, email="a@b.com")
    response = client.post(
        "/users/me/password",
        json={"current_password": "wrong", "new_password": "newpass456"},
        headers=headers,
    )
    assert response.status_code == 401
