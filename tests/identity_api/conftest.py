"""
tests/identity_api/conftest.py
------------------------------
Shared fixtures for the Identity REST API test suite.

Each test gets a real, in-memory container adapted by the real FastAPI app (no
mocks). Helpers register/login users and promote a user to super admin through
the container's own services, so tests exercise the full stack end to end.
"""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from identity.config import IdentityConfig
from identity_api.config import IdentityApiSettings
from identity_api.container import IdentityContainer, build_container
from identity_api.factory import create_identity_app


@pytest.fixture
def container() -> Iterator[IdentityContainer]:
    """A real in-memory identity container (schema created)."""
    c = build_container(IdentityConfig.for_testing())
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def client(container: IdentityContainer) -> Iterator[TestClient]:
    """A TestClient over the identity app backed by the in-memory container."""
    app = create_identity_app(
        settings=IdentityApiSettings(enable_cors=False), container=container
    )
    with TestClient(app) as test_client:
        yield test_client


def register(
    client: TestClient,
    *,
    email: str = "user@example.com",
    password: str = "password123",
    full_name: str = "User",
) -> dict[str, object]:
    """Register a user and return the parsed JSON profile."""
    response = client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def login(
    client: TestClient,
    *,
    email: str = "user@example.com",
    password: str = "password123",
) -> dict[str, str]:
    """Log in and return the token body."""
    response = client.post(
        "/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    tokens: dict[str, str] = response.json()
    return tokens


def auth_headers(access_token: str) -> dict[str, str]:
    """Build a bearer Authorization header."""
    return {"Authorization": f"Bearer {access_token}"}


def register_and_login(
    client: TestClient,
    *,
    email: str = "user@example.com",
    password: str = "password123",
) -> tuple[str, dict[str, str]]:
    """Register + login; return (user_id, bearer headers)."""
    profile = register(client, email=email, password=password)
    tokens = login(client, email=email, password=password)
    return str(profile["id"]), auth_headers(tokens["access_token"])


def promote_super_admin(container: IdentityContainer, user_id: str) -> None:
    """Grant the global super-admin role to a user via the container."""
    with container.unit_of_work() as uow:
        container.user_service(uow.session).set_super_admin(
            UUID(user_id), is_super_admin=True
        )
