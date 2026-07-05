"""
tests/cameras/conftest.py
-------------------------
Shared fixtures for the Camera Management test suite.

Every fixture wires the **real** stack — real Identity components (Argon2 with
cheap test parameters, real JWT service, in-memory SQLite via SQLAlchemy), the
real camera service, and the real FastAPI app — with no mocks. A
:class:`~tests.identity.conftest.FakeClock` gives deterministic time.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

# Register every ORM model (including cameras) on the shared metadata.
import cameras.orm  # noqa: F401
import identity.infrastructure.models  # noqa: F401
import organizations.orm  # noqa: F401
import projects.orm  # noqa: F401
from cameras.api.config import CameraApiSettings
from cameras.api.container import CameraContainer, build_camera_container
from cameras.api.factory import create_camera_app
from cameras.factory import build_camera_service
from cameras.permissions import default_camera_registry
from cameras.service import CameraService
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity

from tests.identity.conftest import FakeClock


# ── Service-level (domain + persistence) fixtures ───────────────────────────
@pytest.fixture
def clock() -> FakeClock:
    """A fake clock frozen at a fixed instant."""
    return FakeClock()


@pytest.fixture
def components(clock: FakeClock) -> Iterator[IdentityComponents]:
    """Real identity components (camera-aware registry) over in-memory SQLite."""
    comp = build_identity(
        IdentityConfig.for_testing(),
        clock=clock,
        permissions=default_camera_registry(),
    )
    comp.database.create_all()
    try:
        yield comp
    finally:
        comp.database.dispose()


@pytest.fixture
def session(components: IdentityComponents) -> Iterator[Session]:
    """A session bound to the in-memory database."""
    s = components.database.session()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def service(components: IdentityComponents, session: Session) -> CameraService:
    """A camera service bound to the in-memory session."""
    return build_camera_service(session, clock=components.clock)


# ── REST-level fixtures ─────────────────────────────────────────────────────
@pytest.fixture
def container() -> Iterator[CameraContainer]:
    """A real in-memory camera container (schema created)."""
    c = build_camera_container(IdentityConfig.for_testing())
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def client(container: CameraContainer) -> Iterator[TestClient]:
    """A TestClient over the camera app backed by the in-memory container."""
    app = create_camera_app(
        settings=CameraApiSettings(enable_cors=False), container=container
    )
    with TestClient(app) as test_client:
        yield test_client


# ── HTTP helpers ────────────────────────────────────────────────────────────
def auth_headers(access_token: str) -> dict[str, str]:
    """Build a bearer Authorization header."""
    return {"Authorization": f"Bearer {access_token}"}


def register_and_login(
    client: TestClient,
    *,
    email: str,
    password: str = "password123",
    full_name: str = "User",
) -> tuple[str, dict[str, str]]:
    """Register + login a user; return (user_id, bearer headers)."""
    registered = client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert registered.status_code == 201, registered.text
    user_id = str(registered.json()["id"])
    logged_in = client.post(
        "/auth/login", json={"email": email, "password": password}
    )
    assert logged_in.status_code == 200, logged_in.text
    return user_id, auth_headers(logged_in.json()["access_token"])


def create_org(
    client: TestClient, headers: dict[str, str], *, name: str
) -> dict[str, Any]:
    """Create an organization and return its JSON body."""
    response = client.post("/organizations", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def create_project(
    client: TestClient, headers: dict[str, str], *, org_id: str, name: str
) -> dict[str, Any]:
    """Create a project and return its JSON body."""
    response = client.post(
        "/projects",
        json={"organization_id": org_id, "name": name},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def add_project_member(
    client: TestClient,
    owner_headers: dict[str, str],
    *,
    project_id: str,
    user_id: str,
    role: str,
) -> None:
    """Add a user to a project with a role (as an authorised owner)."""
    response = client.post(
        f"/projects/{project_id}/members",
        json={"user_id": user_id, "role": role},
        headers=owner_headers,
    )
    assert response.status_code == 201, response.text


def owner_with_project(
    client: TestClient, *, email: str = "owner@example.com"
) -> tuple[dict[str, str], str, str]:
    """
    Set up an owner with an organization and a project.

    Returns ``(owner_headers, org_id, project_id)``. The owner is the org admin
    and the project manager, so they hold every camera permission.
    """
    _, headers = register_and_login(client, email=email)
    org = create_org(client, headers, name="Acme Retail")
    project = create_project(client, headers, org_id=org["id"], name="Store 1")
    return headers, org["id"], project["id"]


def sample_camera_body(project_id: str, *, name: str = "Front Door") -> dict[str, Any]:
    """A valid create-camera request body for an RTSP camera."""
    return {
        "project_id": project_id,
        "name": name,
        "stream_url": "rtsp://camera.local/stream",
        "type": "rtsp",
    }
