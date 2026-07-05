"""
tests/runtime/test_recovery.py
------------------------------
Crash-recovery tests for the
:class:`~runtime.supervisors.processing.ProcessingSupervisor`.

The recovery model: a job the runtime intends to keep alive (the *desired-running*
set) whose live run has vanished or faulted is treated as a crash and restarted
according to its camera's :class:`~cameras.domain.ReconnectPolicy` — bounded
retries, spaced by the policy's backoff. A crash is simulated realistically by
stopping the run directly on the frozen engine (as if the pipeline thread died),
without touching the supervisor's desired set.

Recovery is driven explicitly via ``recover_once`` here (the health supervisor is
quiet in these fixtures) except for the final test, which enables the live
auto-recovery loop and waits for it.
"""

from __future__ import annotations

import time
from uuid import UUID

from cameras.domain import ReconnectPolicy
from processing.api.container import ProcessingContainer
from processing.domain import ProcessingProfile, ProcessingState
from runtime.platform_runtime import PlatformRuntime

from tests.runtime.conftest import runtime_config, seed_camera_job, wait_until


def _crash(runtime: PlatformRuntime, job_id: UUID) -> None:
    """Simulate a pipeline crash: drop the live run out from under the runtime."""
    runtime.processing_container.engine.stop(job_id)


def test_recovers_a_crashed_job(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A crashed desired-running job is restarted on the next recovery pass."""
    _, job_id = seed_camera_job(container, profile=ProcessingProfile.realtime())
    assert job_id is not None
    supervisor = runtime.processing_supervisor
    supervisor.start_job(job_id)
    assert wait_until(lambda: runtime.processing_container.engine.is_live(job_id))

    _crash(runtime, job_id)
    assert runtime.processing_container.engine.is_live(job_id) is False
    assert job_id in supervisor.desired_running  # still intended to run

    recovered = supervisor.recover_once()
    assert recovered == [job_id]
    assert wait_until(lambda: runtime.processing_container.engine.is_live(job_id))


def test_healthy_job_is_not_recovered(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A still-live job is left untouched and resets its retry counter."""
    _, job_id = seed_camera_job(container, profile=ProcessingProfile.realtime())
    assert job_id is not None
    supervisor = runtime.processing_supervisor
    supervisor.start_job(job_id)
    assert wait_until(lambda: runtime.processing_container.engine.is_live(job_id))

    assert supervisor.recover_once() == []


def test_completed_job_is_dropped_not_recovered(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A finite job that completed normally leaves the desired set (no restart)."""
    _, job_id = seed_camera_job(container, profile=ProcessingProfile.offline_batch())
    assert job_id is not None
    supervisor = runtime.processing_supervisor
    supervisor.start_job(job_id)

    engine = runtime.processing_container.engine
    assert wait_until(
        lambda: (s := engine.status(job_id)) is not None
        and s.state is ProcessingState.COMPLETED
    )

    assert supervisor.recover_once() == []
    assert job_id not in supervisor.desired_running


def test_gives_up_after_max_retries(
    container: ProcessingContainer,
) -> None:
    """Recovery stops after the reconnect policy's ``max_retries`` and abandons.

    Each recovery pass is driven explicitly (the supervisor is quiet), and every
    pass crashes the job *before* reconciling, so no healthy pass resets the retry
    counter and it climbs to the ceiling. Driving it through ``wait_until`` keeps
    the assertion robust to the reconnect-policy backoff window: a pass skipped by
    backoff simply retries on the next poll, and the terminal condition — the job
    dropped from the desired-running set — is unambiguous.
    """
    policy = ReconnectPolicy(enabled=True, max_retries=2, backoff_seconds=0.001)
    rt = PlatformRuntime(
        runtime_config(), processing_container=container
    ).start()
    try:
        _, job_id = seed_camera_job(
            container, profile=ProcessingProfile.realtime(), reconnect=policy
        )
        assert job_id is not None
        supervisor = rt.processing_supervisor
        engine = container.engine
        supervisor.start_job(job_id)
        assert wait_until(lambda: engine.is_live(job_id))

        def crash_then_reconcile() -> bool:
            # Keep the job crashed at every reconcile so retries accumulate; stop
            # once the supervisor abandons it (drops it from the desired set).
            if engine.is_live(job_id):
                engine.stop(job_id)
            time.sleep(policy.backoff_seconds * 5)
            supervisor.recover_once()
            return job_id not in supervisor.desired_running

        assert wait_until(crash_then_reconcile, timeout=3.0)
        assert engine.is_live(job_id) is False
    finally:
        rt.close()


def test_disabled_reconnect_policy_abandons_immediately(
    container: ProcessingContainer,
) -> None:
    """A crashed job whose camera disables reconnect is abandoned, not restarted."""
    policy = ReconnectPolicy(enabled=False)
    rt = PlatformRuntime(
        runtime_config(), processing_container=container
    ).start()
    try:
        _, job_id = seed_camera_job(
            container, profile=ProcessingProfile.realtime(), reconnect=policy
        )
        assert job_id is not None
        supervisor = rt.processing_supervisor
        supervisor.start_job(job_id)
        assert wait_until(lambda: container.engine.is_live(job_id))

        container.engine.stop(job_id)
        assert supervisor.recover_once() == []
        assert job_id not in supervisor.desired_running
        assert container.engine.is_live(job_id) is False
    finally:
        rt.close()


def test_auto_recovery_loop_restarts_a_crash(
    container: ProcessingContainer,
) -> None:
    """The background health loop restarts a crash when ``auto_recover`` is on."""
    rt = PlatformRuntime(
        runtime_config(auto_recover=True, health_interval_seconds=0.05),
        processing_container=container,
    ).start()
    try:
        _, job_id = seed_camera_job(container, profile=ProcessingProfile.realtime())
        assert job_id is not None
        rt.processing_supervisor.start_job(job_id)
        assert wait_until(lambda: container.engine.is_live(job_id))

        container.engine.stop(job_id)
        # No manual recover_once: the monitor thread must bring it back.
        assert wait_until(
            lambda: container.engine.is_live(job_id), timeout=3.0
        )
    finally:
        rt.close()
