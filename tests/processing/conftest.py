"""
tests/processing/conftest.py
----------------------------
Shared fixtures for the Processing Pipeline test suite.

Every fixture wires the **real** stack — real Identity components (Argon2 with
cheap test parameters, real JWT service, in-memory SQLite via SQLAlchemy), a real
in-process :class:`~local_event_bus.LocalEventBus`, the real
:class:`~processing.engine.LocalProcessingEngine`, the real
:class:`~processing.service.ProcessingService`, and the real FastAPI app — with
no mocks. A :class:`~tests.identity.conftest.FakeClock` gives deterministic time.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

# Register every ORM model (including cameras + processing_jobs) on the metadata.
import cameras.orm  # noqa: F401
import identity.infrastructure.models  # noqa: F401
import organizations.orm  # noqa: F401
import processing.orm  # noqa: F401
import projects.orm  # noqa: F401
from cameras.domain import Camera, CameraType
from cameras.factory import build_camera_service
from event import Event
from event_bus import EventBus
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity
from local_event_bus import LocalEventBus

from processing.api.config import ProcessingApiSettings
from processing.api.container import ProcessingContainer, build_processing_container
from processing.api.factory import create_processing_app
from processing.engine import LocalProcessingEngine
from processing.factory import build_processing_service
from processing.permissions import default_processing_registry
from processing.service import ProcessingService
from tests.identity.conftest import FakeClock


# ── Service-level (domain + persistence + runtime) fixtures ─────────────────
@pytest.fixture
def clock() -> FakeClock:
    """A fake clock frozen at a fixed instant."""
    return FakeClock()


@pytest.fixture
def components(clock: FakeClock) -> Iterator[IdentityComponents]:
    """Real identity components (processing-aware registry) over in-memory SQLite."""
    comp = build_identity(
        IdentityConfig.for_testing(),
        clock=clock,
        permissions=default_processing_registry(),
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
def bus() -> LocalEventBus:
    """A real in-process event bus."""
    return LocalEventBus()


@pytest.fixture
def engine(
    bus: LocalEventBus, clock: FakeClock
) -> Iterator[LocalProcessingEngine]:
    """A real processing engine; every live run is stopped on teardown."""
    eng = LocalProcessingEngine(bus=bus, clock=clock)
    try:
        yield eng
    finally:
        eng.close()


@pytest.fixture
def service(
    components: IdentityComponents,
    session: Session,
    engine: LocalProcessingEngine,
) -> ProcessingService:
    """A processing service bound to the in-memory session and the engine."""
    return build_processing_service(
        session, engine=engine, clock=components.clock
    )


@pytest.fixture
def sample_camera(
    components: IdentityComponents, session: Session
) -> Camera:
    """A persisted camera the service can attach jobs to (no project FK check needed)."""
    return build_camera_service(session, clock=components.clock).create(
        project_id=uuid4(),
        name="Front Door",
        stream_url="rtsp://camera.local/stream",
        type=CameraType.RTSP,
    )


# ── REST-level fixtures ─────────────────────────────────────────────────────
@pytest.fixture
def container() -> Iterator[ProcessingContainer]:
    """
    A real in-memory processing container (schema created).

    Pins the deterministic placeholder pipeline: these REST/service tests attach
    jobs to fake ``rtsp://`` cameras that a real OpenCV capture cannot open, so
    they must not auto-switch to the CV pipeline when its stack is installed.
    """
    c = build_processing_container(IdentityConfig.for_testing(), use_cv=False)
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def client(container: ProcessingContainer) -> Iterator[TestClient]:
    """A TestClient over the processing app backed by the in-memory container."""
    app = create_processing_app(
        settings=ProcessingApiSettings(enable_cors=False), container=container
    )
    with TestClient(app) as test_client:
        yield test_client


# ── Helpers ──────────────────────────────────────────────────────────────
def wait_until(predicate: Callable[[], bool], *, timeout: float = 3.0) -> bool:
    """Poll ``predicate`` until true or ``timeout`` elapses; return the result."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def collect_events(bus: EventBus) -> list[Event]:
    """Subscribe a collector to every base :class:`~event.Event` on ``bus``."""
    collected: list[Event] = []
    bus.subscribe(Event, collected.append)
    return collected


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


def create_camera(
    container: ProcessingContainer,
    *,
    project_id: str,
    name: str = "Front Door",
) -> str:
    """
    Create a camera directly via the container's camera service (setup helper).

    The processing app deliberately does not mount the camera router, so tests
    create the camera a job attaches to through the service, committing to the
    same in-memory database the HTTP requests read.
    """
    uow = container.identity.unit_of_work()
    try:
        camera = container.camera_service(uow.session).create(
            project_id=UUID(project_id),
            name=name,
            stream_url="rtsp://camera.local/stream",
            type=CameraType.RTSP,
        )
        uow.commit()
        return str(camera.camera_id)
    finally:
        uow.session.close()


def owner_with_project_and_camera(
    client: TestClient,
    container: ProcessingContainer,
    *,
    email: str = "owner@example.com",
) -> tuple[dict[str, str], str, str]:
    """
    Set up an owner with an org, a project, and a camera.

    Returns ``(owner_headers, project_id, camera_id)``. The owner is the org
    admin and project manager, so they hold every processing permission.
    """
    _, headers = register_and_login(client, email=email)
    org = create_org(client, headers, name="Acme Retail")
    project = create_project(client, headers, org_id=org["id"], name="Store 1")
    camera_id = create_camera(container, project_id=project["id"])
    return headers, project["id"], camera_id


def job_body(camera_id: str, *, name: str = "Front Pipeline", **extra: Any) -> dict[str, Any]:
    """A valid create-processing-job request body."""
    body: dict[str, Any] = {"camera_id": camera_id, "name": name}
    body.update(extra)
    return body
