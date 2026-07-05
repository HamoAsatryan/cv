"""Integration tests for the ProcessingService over a real DB + engine."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from cameras.domain import Camera
from cameras.errors import CameraNotFoundError

from processing.domain import ProcessingJob, ProcessingProfile, ProcessingState
from processing.errors import (
    ProcessingJobAlreadyExistsError,
    ProcessingJobNotFoundError,
    ProcessingStateError,
)
from processing.service import ProcessingService
from tests.processing.conftest import wait_until


def _create(
    service: ProcessingService,
    session: Session,
    camera: Camera,
    *,
    name: str = "Pipeline",
    profile: ProcessingProfile | None = None,
) -> ProcessingJob:
    job = service.create(
        camera_id=camera.camera_id,
        name=name,
        profile=profile if profile is not None else ProcessingProfile.realtime(),
    )
    session.commit()
    return job


def test_create_persists_pending_job(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    job = _create(service, session, sample_camera)
    fetched = service.get(job.job_id)
    assert fetched.state is ProcessingState.PENDING
    assert fetched.camera_id == sample_camera.camera_id
    assert fetched.project_id == sample_camera.project_id
    assert fetched.event_source == sample_camera.event_source


def test_create_unknown_camera_raises(service: ProcessingService) -> None:
    with pytest.raises(CameraNotFoundError):
        service.create(
            camera_id=uuid4(),
            name="Nope",
            profile=ProcessingProfile.realtime(),
        )


def test_duplicate_name_within_project_rejected(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    _create(service, session, sample_camera, name="Dup")
    with pytest.raises(ProcessingJobAlreadyExistsError):
        _create(service, session, sample_camera, name="Dup")


def test_get_unknown_raises(service: ProcessingService) -> None:
    with pytest.raises(ProcessingJobNotFoundError):
        service.get(uuid4())


def test_start_persists_running_and_goes_live(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    job = _create(service, session, sample_camera)
    status = service.start(job.job_id)
    session.commit()
    assert status.job.state is ProcessingState.RUNNING
    assert wait_until(
        lambda: service.status(job.job_id).effective_state
        is ProcessingState.RUNNING
    )


def test_start_twice_rejected(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    job = _create(service, session, sample_camera)
    service.start(job.job_id)
    session.commit()
    with pytest.raises(ProcessingStateError):
        service.start(job.job_id)


def test_stop_and_restart(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    job = _create(service, session, sample_camera)
    service.start(job.job_id)
    session.commit()
    stopped = service.stop(job.job_id)
    session.commit()
    assert stopped.job.state is ProcessingState.STOPPED
    assert stopped.session is None
    restarted = service.restart(job.job_id)
    session.commit()
    assert restarted.job.state is ProcessingState.RUNNING


def test_pause_resume(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    job = _create(service, session, sample_camera)
    service.start(job.job_id)
    session.commit()
    paused = service.pause(job.job_id)
    session.commit()
    assert paused.job.state is ProcessingState.PAUSED
    resumed = service.resume(job.job_id)
    session.commit()
    assert resumed.job.state is ProcessingState.RUNNING


def test_batch_job_completes(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    job = _create(
        service,
        session,
        sample_camera,
        name="Batch",
        profile=ProcessingProfile.offline_batch(),
    )
    service.start(job.job_id)
    session.commit()
    assert wait_until(
        lambda: service.status(job.job_id).effective_state
        is ProcessingState.COMPLETED
    )


def test_health_without_live_run_derives_from_record(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    job = _create(service, session, sample_camera)
    health = service.health(job.job_id)
    assert health.state is ProcessingState.PENDING


def test_list_for_project_and_camera(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    _create(service, session, sample_camera, name="A")
    _create(service, session, sample_camera, name="B")
    project_jobs = service.list_for_project(sample_camera.project_id)
    camera_jobs = service.list_for_camera(sample_camera.camera_id)
    assert {j.name for j in project_jobs} == {"A", "B"}
    assert {j.name for j in camera_jobs} == {"A", "B"}


def test_delete_stops_and_removes(
    service: ProcessingService, session: Session, sample_camera: Camera
) -> None:
    job = _create(service, session, sample_camera)
    service.delete(job.job_id)
    session.commit()
    with pytest.raises(ProcessingJobNotFoundError):
        service.get(job.job_id)
