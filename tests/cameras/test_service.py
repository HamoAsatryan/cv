"""Integration tests for the CameraService over a real in-memory database."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from cameras.domain import (
    Camera,
    CameraSettings,
    CameraStatus,
    CameraType,
    HealthState,
    Resolution,
)
from cameras.errors import (
    CameraAlreadyExistsError,
    CameraNotFoundError,
    CameraStateError,
)
from cameras.service import CameraService


def _create(service: CameraService, session: Session, **overrides: object) -> Camera:
    project_id = overrides.pop("project_id", uuid4())
    kwargs: dict[str, object] = {
        "project_id": project_id,
        "name": "Front Door",
        "stream_url": "rtsp://camera.local/stream",
        "type": CameraType.RTSP,
    }
    kwargs.update(overrides)
    camera = service.create(**kwargs)  # type: ignore[arg-type]
    session.commit()
    return camera


def test_create_persists_and_defaults_to_stopped(
    service: CameraService, session: Session
) -> None:
    camera = _create(service, session)
    assert camera.status is CameraStatus.STOPPED
    fetched = service.get(camera.camera_id)
    assert fetched.name == "Front Door"
    assert fetched.type is CameraType.RTSP
    assert fetched.settings == CameraSettings()


def test_create_disabled(service: CameraService, session: Session) -> None:
    camera = _create(service, session, enabled=False)
    assert camera.status is CameraStatus.DISABLED
    assert camera.is_enabled is False


def test_name_unique_within_project_only(
    service: CameraService, session: Session
) -> None:
    project = uuid4()
    _create(service, session, project_id=project, name="Cam")
    # Same name in a different project is fine.
    _create(service, session, project_id=uuid4(), name="Cam")
    # But a duplicate within the same project is rejected.
    with pytest.raises(CameraAlreadyExistsError):
        _create(service, session, project_id=project, name="Cam")


def test_get_unknown_raises(service: CameraService) -> None:
    with pytest.raises(CameraNotFoundError):
        service.get(uuid4())


def test_update_partial_fields(service: CameraService, session: Session) -> None:
    camera = _create(service, session)
    updated = service.update(
        camera.camera_id,
        name="Back Door",
        settings=CameraSettings(resolution=Resolution(1280, 720), fps=30),
    )
    session.commit()
    assert updated.name == "Back Door"
    assert updated.settings.fps == 30
    assert updated.stream_url == camera.stream_url  # untouched


def test_update_enabled_toggles_status(
    service: CameraService, session: Session
) -> None:
    camera = _create(service, session)
    disabled = service.update(camera.camera_id, enabled=False)
    session.commit()
    assert disabled.status is CameraStatus.DISABLED
    enabled = service.update(camera.camera_id, enabled=True)
    session.commit()
    assert enabled.status is CameraStatus.STOPPED


def test_rename_collision_rejected(
    service: CameraService, session: Session
) -> None:
    project = uuid4()
    _create(service, session, project_id=project, name="A")
    b = _create(service, session, project_id=project, name="B")
    with pytest.raises(CameraAlreadyExistsError):
        service.update(b.camera_id, name="A")


def test_lifecycle_start_stop_restart(
    service: CameraService, session: Session
) -> None:
    camera = _create(service, session)
    assert service.start(camera.camera_id).status is CameraStatus.RUNNING
    session.commit()
    assert service.stop(camera.camera_id).status is CameraStatus.STOPPED
    session.commit()
    assert service.restart(camera.camera_id).status is CameraStatus.RUNNING
    session.commit()


def test_start_disabled_raises(service: CameraService, session: Session) -> None:
    camera = _create(service, session, enabled=False)
    with pytest.raises(CameraStateError):
        service.start(camera.camera_id)


def test_delete(service: CameraService, session: Session) -> None:
    camera = _create(service, session)
    service.delete(camera.camera_id)
    session.commit()
    with pytest.raises(CameraNotFoundError):
        service.get(camera.camera_id)


def test_delete_unknown_raises(service: CameraService) -> None:
    with pytest.raises(CameraNotFoundError):
        service.delete(uuid4())


def test_list_for_project(service: CameraService, session: Session) -> None:
    project = uuid4()
    _create(service, session, project_id=project, name="A")
    _create(service, session, project_id=project, name="B")
    _create(service, session, project_id=uuid4(), name="C")
    listed = service.list_for_project(project)
    assert {c.name for c in listed} == {"A", "B"}


def test_health_reflects_state(service: CameraService, session: Session) -> None:
    camera = _create(service, session)
    assert service.health_check(camera.camera_id).state is HealthState.DEGRADED
    service.start(camera.camera_id)
    session.commit()
    health = service.health_check(camera.camera_id)
    assert health.state is HealthState.HEALTHY
    assert health.is_healthy is True
    service.update(camera.camera_id, enabled=False)
    session.commit()
    assert service.health_check(camera.camera_id).state is HealthState.UNKNOWN
