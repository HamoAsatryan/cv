"""Unit tests for the framework-free Processing domain (aggregate + profiles)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from processing.domain import (
    HealthState,
    ProcessingJob,
    ProcessingProfile,
    ProcessingState,
    ProfileName,
    classify_health,
)
from processing.errors import ProcessingStateError

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _job(state: ProcessingState = ProcessingState.PENDING) -> ProcessingJob:
    return ProcessingJob(
        job_id=uuid4(),
        camera_id=uuid4(),
        project_id=uuid4(),
        name="Pipeline",
        profile=ProcessingProfile.realtime(),
        state=state,
        created_at=NOW,
        updated_at=NOW,
    )


# ── Profiles ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "name",
    [
        ProfileName.REALTIME,
        ProfileName.HIGH_ACCURACY,
        ProfileName.LOW_LATENCY,
        ProfileName.OFFLINE_BATCH,
    ],
)
def test_every_profile_has_a_preset(name: ProfileName) -> None:
    profile = ProcessingProfile.for_name(name)
    assert profile.name is name


def test_offline_batch_is_finite_and_unpaced() -> None:
    profile = ProcessingProfile.offline_batch()
    assert profile.continuous is False
    assert profile.frame_interval_seconds == 0.0


def test_realtime_is_continuous_and_paced() -> None:
    profile = ProcessingProfile.realtime()
    assert profile.continuous is True
    assert profile.frame_interval_seconds > 0.0


def test_profile_round_trips_through_dict() -> None:
    profile = ProcessingProfile.high_accuracy()
    assert ProcessingProfile.from_dict(profile.to_dict()) == profile


def test_invalid_profile_values_rejected() -> None:
    with pytest.raises(ValueError):
        ProcessingProfile(name=ProfileName.REALTIME, detection_interval=0)


# ── Derived identity ──────────────────────────────────────────────────────
def test_event_source_matches_camera_scheme() -> None:
    job = _job()
    assert job.event_source == f"camera:{job.camera_id}"


# ── State machine ─────────────────────────────────────────────────────────
def test_start_from_pending_runs() -> None:
    job = _job().start(now=NOW)
    assert job.state is ProcessingState.RUNNING
    assert job.last_started_at == NOW


def test_start_when_active_rejected() -> None:
    running = _job(ProcessingState.RUNNING)
    with pytest.raises(ProcessingStateError):
        running.start(now=NOW)


def test_pause_resume_cycle() -> None:
    running = _job(ProcessingState.RUNNING)
    paused = running.pause(now=NOW)
    assert paused.state is ProcessingState.PAUSED
    assert paused.resume(now=NOW).state is ProcessingState.RUNNING


def test_pause_requires_running() -> None:
    with pytest.raises(ProcessingStateError):
        _job(ProcessingState.STOPPED).pause(now=NOW)


def test_resume_requires_paused() -> None:
    with pytest.raises(ProcessingStateError):
        _job(ProcessingState.RUNNING).resume(now=NOW)


def test_stop_is_idempotent_and_rejects_pending() -> None:
    stopped = _job(ProcessingState.STOPPED)
    assert stopped.stop(now=NOW) is stopped
    with pytest.raises(ProcessingStateError):
        _job(ProcessingState.PENDING).stop(now=NOW)


def test_restart_from_any_state_runs() -> None:
    for state in ProcessingState:
        assert _job(state).restart(now=NOW).state is ProcessingState.RUNNING


def test_mark_completed_and_error() -> None:
    running = _job(ProcessingState.RUNNING)
    assert running.mark_completed(now=NOW).state is ProcessingState.COMPLETED
    errored = running.mark_error("boom", now=NOW)
    assert errored.state is ProcessingState.ERROR
    assert errored.last_error == "boom"


def test_with_profile_rejected_while_active() -> None:
    running = _job(ProcessingState.RUNNING)
    with pytest.raises(ProcessingStateError):
        running.with_profile(ProcessingProfile.offline_batch(), now=NOW)


# ── Health classification ─────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (ProcessingState.RUNNING, HealthState.HEALTHY),
        (ProcessingState.PAUSED, HealthState.DEGRADED),
        (ProcessingState.STOPPED, HealthState.DEGRADED),
        (ProcessingState.COMPLETED, HealthState.DEGRADED),
        (ProcessingState.ERROR, HealthState.UNHEALTHY),
        (ProcessingState.PENDING, HealthState.UNKNOWN),
    ],
)
def test_health_classification(
    state: ProcessingState, expected: HealthState
) -> None:
    health, _ = classify_health(state, None)
    assert health is expected
