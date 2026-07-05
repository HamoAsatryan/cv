"""
tests/runtime/test_restart.py
-----------------------------
Restart tests for :class:`~runtime.platform_runtime.PlatformRuntime`.

Restart is a full stop → start with a freshly-wired manager. These tests assert
the two properties that make restart safe: startup *restore* reconnects the
pipelines of jobs that were running before the stop, and the freshly-composed
analytics stack is re-attached to the shared bus so new events are persisted
again after the restart.
"""

from __future__ import annotations

from event_types import EntryEvent
from processing.api.container import ProcessingContainer
from processing.domain import ProcessingProfile
from runtime.platform_runtime import PlatformRuntime
from storage import EventQuery

from tests.runtime.conftest import runtime_config, seed_camera_job, wait_until


def _entry(track_id: int) -> EntryEvent:
    return EntryEvent(
        source="entrance_camera",
        payload={"track_id": track_id, "frame": track_id, "time_sec": 1.0},
    )


def test_restart_reconnects_previously_running_jobs(
    container: ProcessingContainer,
) -> None:
    """A running job is reconnected by startup restore after a restart."""
    rt = PlatformRuntime(
        runtime_config(), processing_container=container
    ).start()
    try:
        _, job_id = seed_camera_job(container, profile=ProcessingProfile.realtime())
        assert job_id is not None
        rt.processing_supervisor.start_job(job_id)
        assert wait_until(lambda: container.engine.is_live(job_id))

        rt.restart()

        assert rt.is_running is True
        assert wait_until(lambda: container.engine.is_live(job_id))
        assert job_id in rt.processing_supervisor.desired_running
    finally:
        rt.close()


def test_restart_does_not_start_pending_jobs(
    container: ProcessingContainer,
) -> None:
    """A never-started (PENDING) job stays idle across a restart."""
    rt = PlatformRuntime(
        runtime_config(), processing_container=container
    ).start()
    try:
        _, job_id = seed_camera_job(container, profile=ProcessingProfile.realtime())
        assert job_id is not None  # created PENDING, never started

        rt.restart()

        assert container.engine.is_live(job_id) is False
        assert job_id not in rt.processing_supervisor.desired_running
        assert rt.status().jobs_running == 0
    finally:
        rt.close()


def test_restart_reattaches_storage_to_the_shared_bus(
    container: ProcessingContainer,
) -> None:
    """After a restart the freshly-wired storage bridge persists new events."""
    rt = PlatformRuntime(
        runtime_config(), processing_container=container
    ).start()
    try:
        rt.restart()

        rt.event_bus.publish(_entry(1))
        rt.event_bus.publish(_entry(2))
        rt.platform.storage.bridge.flush()

        assert rt.platform.storage.repository.count(EventQuery()) == 2
    finally:
        rt.close()


def test_restart_with_no_state_is_healthy(
    container: ProcessingContainer,
) -> None:
    """Restarting an empty platform leaves it running and healthy."""
    rt = PlatformRuntime(
        runtime_config(), processing_container=container
    ).start()
    try:
        again = rt.restart()
        assert again is rt
        assert rt.is_running is True
        assert rt.health().is_healthy is True
    finally:
        rt.close()
