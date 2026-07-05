"""
tests/runtime/test_api.py
-------------------------
REST tests for the Runtime control-plane API.

They drive the real FastAPI app over a real, injected processing container (so
identity/auth is genuine and survives a runtime stop). They assert the wire
contract of the five endpoints — ``GET /runtime``, ``GET /runtime/health``,
``POST /runtime/{start,stop,restart}`` — and the authorization rules: reads
require any authenticated user, mutations require the super-admin role.
"""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from processing.api.container import ProcessingContainer
from runtime.api.config import RuntimeApiSettings
from runtime.api.factory import create_runtime_app

from tests.runtime.conftest import runtime_config


@pytest.fixture
def client(container: ProcessingContainer) -> Iterator[TestClient]:
    """A TestClient over the runtime app backed by the injected container."""
    app = create_runtime_app(
        settings=RuntimeApiSettings(enable_cors=False),
        runtime_config=runtime_config(),
        container=container,
    )
    with TestClient(app) as test_client:
        yield test_client


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_and_login(
    client: TestClient, *, email: str, password: str = "password123"
) -> tuple[str, dict[str, str]]:
    registered = client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": "Op"},
    )
    assert registered.status_code == 201, registered.text
    user_id = str(registered.json()["id"])
    logged_in = client.post(
        "/auth/login", json={"email": email, "password": password}
    )
    assert logged_in.status_code == 200, logged_in.text
    return user_id, _auth_headers(logged_in.json()["access_token"])


def _promote_super_admin(container: ProcessingContainer, user_id: str) -> None:
    with container.identity.unit_of_work() as uow:
        container.identity.user_service(uow.session).set_super_admin(
            UUID(user_id), is_super_admin=True
        )


def test_get_runtime_status_requires_auth(client: TestClient) -> None:
    """The status endpoint rejects anonymous callers."""
    assert client.get("/runtime").status_code == 401


def test_get_runtime_status_for_authenticated_user(
    client: TestClient,
) -> None:
    """Any authenticated user can read the runtime status snapshot."""
    _, headers = _register_and_login(client, email="user@example.com")
    response = client.get("/runtime", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["running"] is True
    assert body["cameras_total"] == 0
    assert body["jobs_total"] == 0
    assert "overall" in body["health"]


def test_get_runtime_health(client: TestClient) -> None:
    """The health endpoint returns a fused report over the five components."""
    _, headers = _register_and_login(client, email="user@example.com")
    response = client.get("/runtime/health", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    names = {component["name"] for component in body["components"]}
    assert names == {"storage", "analytics", "realtime", "cameras", "processing"}


def test_lifecycle_endpoints_require_super_admin(
    client: TestClient,
) -> None:
    """A non-admin authenticated user is forbidden from lifecycle control."""
    _, headers = _register_and_login(client, email="plain@example.com")
    for path in ("/runtime/start", "/runtime/stop", "/runtime/restart"):
        assert client.post(path, headers=headers).status_code == 403, path


def test_lifecycle_endpoints_reject_anonymous(client: TestClient) -> None:
    """Lifecycle control rejects anonymous callers."""
    for path in ("/runtime/start", "/runtime/stop", "/runtime/restart"):
        assert client.post(path).status_code == 401, path


def test_super_admin_can_stop_and_start(
    client: TestClient, container: ProcessingContainer
) -> None:
    """A super admin can stop the platform and start it again."""
    user_id, headers = _register_and_login(client, email="admin@example.com")
    _promote_super_admin(container, user_id)

    stopped = client.post("/runtime/stop", headers=headers)
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["running"] is False

    # A read still works while stopped (reports a stopped snapshot, no error).
    status = client.get("/runtime", headers=headers)
    assert status.status_code == 200
    assert status.json()["running"] is False

    started = client.post("/runtime/start", headers=headers)
    assert started.status_code == 200, started.text
    assert started.json()["running"] is True


def test_super_admin_can_restart(
    client: TestClient, container: ProcessingContainer
) -> None:
    """A super admin can restart the platform; it comes back running."""
    user_id, headers = _register_and_login(client, email="admin@example.com")
    _promote_super_admin(container, user_id)

    restarted = client.post("/runtime/restart", headers=headers)
    assert restarted.status_code == 200, restarted.text
    assert restarted.json()["running"] is True
