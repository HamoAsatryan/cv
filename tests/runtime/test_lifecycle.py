"""
tests/runtime/test_lifecycle.py
-------------------------------
Lifecycle tests for :class:`~runtime.platform_runtime.PlatformRuntime`.

These assert the startup/shutdown/restart/close contract of the runtime facade:
idempotency, the ``is_running`` flag, the fused status snapshot, the health
report, and the guards that reject use of a stopped or closed runtime.
"""

from __future__ import annotations

import pytest

from processing.api.container import ProcessingContainer
from runtime.errors import RuntimeLifecycleError
from runtime.models import ComponentStatus
from runtime.platform_runtime import PlatformRuntime

from tests.runtime.conftest import runtime_config, seed_camera_job


def test_start_is_idempotent(runtime: PlatformRuntime) -> None:
    """A second ``start`` while running is a no-op and returns the same wiring."""
    assert runtime.is_running is True
    bus = runtime.event_bus
    again = runtime.start()
    assert again is runtime
    assert runtime.event_bus is bus  # same shared bus, not rewired


def test_stop_then_start_is_restartable(runtime: PlatformRuntime) -> None:
    """A soft stop leaves the runtime restartable; start brings it back live."""
    runtime.stop()
    assert runtime.is_running is False

    runtime.start()
    assert runtime.is_running is True
    assert runtime.status().running is True


def test_stop_is_idempotent(runtime: PlatformRuntime) -> None:
    """Stopping an already-stopped runtime is a no-op."""
    runtime.stop()
    runtime.stop()
    assert runtime.is_running is False


def test_status_counts_cameras_and_jobs(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """The status snapshot fuses camera/job counts with a health report."""
    seed_camera_job(container)
    seed_camera_job(container, enabled=False, create_job=False)

    status = runtime.status()
    assert status.running is True
    assert status.cameras_total == 2
    assert status.cameras_enabled == 1
    assert status.jobs_total == 1
    assert status.jobs_running == 0  # created PENDING, never started
    # A quiet, empty-ish platform is healthy overall (nothing unhealthy).
    assert status.health.overall in (
        ComponentStatus.HEALTHY,
        ComponentStatus.UNKNOWN,
    )


def test_health_report_probes_every_component(runtime: PlatformRuntime) -> None:
    """A fresh health probe reports all five supervised components."""
    report = runtime.health()
    names = {component.name for component in report.components}
    assert names == {"storage", "analytics", "realtime", "cameras", "processing"}
    storage = report.component("storage")
    assert storage is not None
    assert storage.status is ComponentStatus.HEALTHY


def test_context_manager_closes_runtime(
    container: ProcessingContainer,
) -> None:
    """The context-manager form starts on enter and closes on exit."""
    with PlatformRuntime(
        runtime_config(), processing_container=container
    ) as rt:
        assert rt.is_running is True
    assert rt.is_running is False
    with pytest.raises(RuntimeLifecycleError):
        rt.status()


def test_closed_runtime_cannot_restart(
    container: ProcessingContainer,
) -> None:
    """A closed runtime rejects start/restart and accessor use."""
    rt = PlatformRuntime(runtime_config(), processing_container=container).start()
    rt.close()

    with pytest.raises(RuntimeLifecycleError):
        rt.start()
    with pytest.raises(RuntimeLifecycleError):
        rt.restart()
    with pytest.raises(RuntimeLifecycleError):
        _ = rt.event_bus


def test_accessors_reject_a_stopped_runtime(runtime: PlatformRuntime) -> None:
    """Supervisor/subsystem accessors require a running runtime."""
    runtime.stop()
    with pytest.raises(RuntimeLifecycleError):
        _ = runtime.processing_supervisor
    with pytest.raises(RuntimeLifecycleError):
        _ = runtime.platform


def test_adopted_container_survives_stop(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A soft stop must not close the externally-owned processing container."""
    runtime.stop()
    # The identity database is still usable after the runtime stops: opening a
    # unit of work and reading succeeds (it would raise if the pool was closed).
    uow = container.identity.unit_of_work()
    try:
        assert container.identity.organization_service(uow.session).list_all() == []
        uow.commit()
    finally:
        uow.session.close()
