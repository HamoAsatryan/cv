"""
cameras/repository.py
---------------------
The SQLAlchemy adapter implementing the Cameras persistence port, bound to a
request session and mapping ORM rows to the framework-free
:class:`~cameras.domain.Camera` aggregate (and back).
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from identity.infrastructure.mapping import ensure_utc

from cameras.domain import Camera, CameraSettings, CameraStatus, CameraType
from cameras.orm import CameraORM
from cameras.ports import CameraRepository


def _to_camera(row: CameraORM) -> Camera:
    return Camera(
        camera_id=UUID(row.id),
        project_id=UUID(row.project_id),
        name=row.name,
        stream_url=row.stream_url,
        type=CameraType(row.type),
        status=CameraStatus(row.status),
        settings=CameraSettings.from_dict(dict(row.settings)),
        last_error=row.last_error,
        last_started_at=(
            ensure_utc(row.last_started_at)
            if row.last_started_at is not None
            else None
        ),
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
    )


class SqlCameraRepository(CameraRepository):
    """A SQLAlchemy-backed camera repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, camera: Camera) -> None:
        self._session.add(
            CameraORM(
                id=str(camera.camera_id),
                project_id=str(camera.project_id),
                name=camera.name,
                stream_url=camera.stream_url,
                type=camera.type.value,
                status=camera.status.value,
                settings=camera.settings.to_dict(),
                last_error=camera.last_error,
                last_started_at=camera.last_started_at,
                created_at=camera.created_at,
                updated_at=camera.updated_at,
            )
        )
        self._session.flush()

    def get(self, camera_id: UUID) -> Camera | None:
        row = self._session.get(CameraORM, str(camera_id))
        return _to_camera(row) if row is not None else None

    def get_by_name(self, project_id: UUID, name: str) -> Camera | None:
        stmt = select(CameraORM).where(
            CameraORM.project_id == str(project_id),
            CameraORM.name == name,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_camera(row) if row is not None else None

    def exists_by_name(self, project_id: UUID, name: str) -> bool:
        stmt = select(CameraORM.id).where(
            CameraORM.project_id == str(project_id),
            CameraORM.name == name,
        )
        return self._session.execute(stmt).first() is not None

    def update(self, camera: Camera) -> None:
        stmt = (
            update(CameraORM)
            .where(CameraORM.id == str(camera.camera_id))
            .values(
                name=camera.name,
                stream_url=camera.stream_url,
                type=camera.type.value,
                status=camera.status.value,
                settings=camera.settings.to_dict(),
                last_error=camera.last_error,
                last_started_at=camera.last_started_at,
                updated_at=camera.updated_at,
            )
        )
        self._session.execute(stmt)

    def remove(self, camera_id: UUID) -> None:
        stmt = delete(CameraORM).where(CameraORM.id == str(camera_id))
        self._session.execute(stmt)

    def list_for_project(self, project_id: UUID) -> list[Camera]:
        stmt = (
            select(CameraORM)
            .where(CameraORM.project_id == str(project_id))
            .order_by(CameraORM.created_at)
        )
        return [_to_camera(row) for row in self._session.execute(stmt).scalars()]


__all__ = ["SqlCameraRepository"]
