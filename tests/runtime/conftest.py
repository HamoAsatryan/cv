"""
tests/runtime/conftest.py
-------------------------
Shared fixtures and helpers for the Platform Runtime integration suite.

Every fixture wires the **real** end-to-end platform — a real
:class:`~processing.api.container.ProcessingContainer` (identity, organizations,
projects, cameras, the processing engine) and a real
:class:`~composition.RetailIntelligencePlatform` (storage, analytics, dashboard,
business, recommendation) — onto one shared in-process event bus, exactly as the
:class:`~runtime.platform_runtime.PlatformRuntime` composes it in production. No
mocks. Isolation comes from in-memory SQLite and immediate persistence, so the
tests are deterministic and free of sleeps except where they explicitly wait for
a background thread.

The runtime uses the placeholder CV pipeline (deterministic, dependency-free), so
an ``offline_batch`` job emits a finite, known number of events and completes,
while a continuous (``realtime``) job stays live until stopped — which is what
lets these tests exercise lifecycle, restore, and crash recovery without OpenCV.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from uuid import UUID, uuid4

import pytest

from cameras.domain import CameraSettings, CameraType, ReconnectPolicy
from composition import PlatformConfig, SubsystemToggles
from identity.config import IdentityConfig
from processing.api.container import ProcessingContainer, build_processing_container
from processing.domain import ProcessingProfile
from storage import BridgeMode, StorageConfig

from runtime.config import RuntimeConfig
from runtime.platform_runtime import PlatformRuntime


# ── Configuration builders ──────────────────────────────────────────────────
def platform_config(*, realtime: bool = True) -> PlatformConfig:
    """A fully-enabled, deterministic, in-memory analytics config."""
    return PlatformConfig(
        toggles=SubsystemToggles(realtime=realtime),
        storage=StorageConfig.sqlite(":memory:"),
        bridge_mode=BridgeMode.IMMEDIATE,
    )


def runtime_config(
    *,
    auto_recover: bool = False,
    health_interval_seconds: float = 3600.0,
    restore_cameras: bool = True,
    restore_jobs: bool = True,
    realtime: bool = True,
) -> RuntimeConfig:
    """
    A runtime config for tests.

    Defaults to a *quiet* supervisor — automatic recovery off and a very long
    health cadence — so the background monitor never fires mid-test and every
    lifecycle/recovery step is driven explicitly. Individual tests opt into a
    short cadence with ``auto_recover=True`` to exercise the live loop.
    """
    return RuntimeConfig(
        platform=platform_config(realtime=realtime),
        identity=IdentityConfig.for_testing(),
        restore_cameras=restore_cameras,
        restore_jobs=restore_jobs,
        auto_recover=auto_recover,
        health_interval_seconds=health_interval_seconds,
        create_schema=True,
        # This suite exercises lifecycle/restore/recovery with the deterministic,
        # dependency-free placeholder pipeline over fake camera URLs, so it pins
        # the pipeline off the auto-detected CV stack.
        use_cv_pipeline=False,
    )


# ── Fixtures ────────────────────────────────────────────────────────────────
@pytest.fixture
def container() -> Iterator[ProcessingContainer]:
    """
    An externally-owned, in-memory processing container (schema created).

    Owning it in the fixture (rather than letting the runtime build it) mirrors
    how the REST control plane keeps identity/auth alive across a runtime
    ``stop`` — and lets a test seed the tenancy graph before starting.
    """
    c = build_processing_container(IdentityConfig.for_testing(), use_cv=False)
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def runtime(container: ProcessingContainer) -> Iterator[PlatformRuntime]:
    """A started runtime adopting the fixture's container (quiet supervisor)."""
    rt = PlatformRuntime(
        runtime_config(), processing_container=container
    ).start()
    try:
        yield rt
    finally:
        rt.close()


# ── Tenancy-graph seeding (through the public services only) ────────────────
def seed_camera_job(
    container: ProcessingContainer,
    *,
    profile: ProcessingProfile | None = None,
    reconnect: ReconnectPolicy | None = None,
    enabled: bool = True,
    camera_type: CameraType = CameraType.RTSP,
    create_job: bool = True,
) -> tuple[UUID, UUID | None]:
    """
    Create an org → project → camera (→ job) graph via the public services.

    Everything is created inside one committed unit of work over the container's
    shared database, so the runtime's supervisors (which open their own units of
    work) see it immediately.

    Returns ``(camera_id, job_id)``; ``job_id`` is ``None`` when ``create_job``
    is ``False``.
    """
    resolved_profile = (
        profile if profile is not None else ProcessingProfile.offline_batch()
    )
    settings = (
        CameraSettings(reconnect=reconnect) if reconnect is not None else None
    )
    uow = container.identity.unit_of_work()
    try:
        identity = container.identity
        auth = identity.authentication_service(uow.session)
        user = auth.register(
            email=f"op-{uuid4()}@example.com",
            password="password123",
            full_name="Operator",
        )
        org = identity.organization_service(uow.session).create(
            name=f"Org {uuid4()}", owner_id=user.user_id
        )
        project = identity.project_service(uow.session).create(
            organization_id=org.organization_id,
            name=f"Project {uuid4()}",
            creator_id=user.user_id,
        )
        camera = container.camera_service(uow.session).create(
            project_id=project.project_id,
            name=f"Camera {uuid4()}",
            stream_url="rtsp://camera.local/stream",
            type=camera_type,
            settings=settings,
            enabled=enabled,
        )
        job_id: UUID | None = None
        if create_job:
            job = container.processing_service(uow.session).create(
                camera_id=camera.camera_id,
                name="Front Pipeline",
                profile=resolved_profile,
            )
            job_id = job.job_id
        uow.commit()
        return camera.camera_id, job_id
    except Exception:
        uow.rollback()
        raise
    finally:
        uow.session.close()


# ── Polling helper ──────────────────────────────────────────────────────────
def wait_until(predicate: Callable[[], bool], *, timeout: float = 3.0) -> bool:
    """Poll ``predicate`` until true or ``timeout`` elapses; return the result."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()
