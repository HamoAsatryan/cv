"""
processing/repository.py
------------------------
The SQLAlchemy adapter implementing the Processing persistence port, bound to a
request session and mapping ORM rows to the framework-free
:class:`~processing.domain.ProcessingJob` aggregate (and back).
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from identity.infrastructure.mapping import ensure_utc

from processing.domain import ProcessingJob, ProcessingProfile, ProcessingState
from processing.orm import ProcessingJobORM
from processing.ports import ProcessingJobRepository


def _to_job(row: ProcessingJobORM) -> ProcessingJob:
    return ProcessingJob(
        job_id=UUID(row.id),
        camera_id=UUID(row.camera_id),
        project_id=UUID(row.project_id),
        name=row.name,
        profile=ProcessingProfile.from_dict(dict(row.profile)),
        state=ProcessingState(row.state),
        last_error=row.last_error,
        last_started_at=(
            ensure_utc(row.last_started_at)
            if row.last_started_at is not None
            else None
        ),
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
    )


class SqlProcessingJobRepository(ProcessingJobRepository):
    """A SQLAlchemy-backed processing-job repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, job: ProcessingJob) -> None:
        self._session.add(
            ProcessingJobORM(
                id=str(job.job_id),
                camera_id=str(job.camera_id),
                project_id=str(job.project_id),
                name=job.name,
                profile=job.profile.to_dict(),
                state=job.state.value,
                last_error=job.last_error,
                last_started_at=job.last_started_at,
                created_at=job.created_at,
                updated_at=job.updated_at,
            )
        )
        self._session.flush()

    def get(self, job_id: UUID) -> ProcessingJob | None:
        row = self._session.get(ProcessingJobORM, str(job_id))
        return _to_job(row) if row is not None else None

    def get_by_name(self, project_id: UUID, name: str) -> ProcessingJob | None:
        stmt = select(ProcessingJobORM).where(
            ProcessingJobORM.project_id == str(project_id),
            ProcessingJobORM.name == name,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_job(row) if row is not None else None

    def exists_by_name(self, project_id: UUID, name: str) -> bool:
        stmt = select(ProcessingJobORM.id).where(
            ProcessingJobORM.project_id == str(project_id),
            ProcessingJobORM.name == name,
        )
        return self._session.execute(stmt).first() is not None

    def update(self, job: ProcessingJob) -> None:
        stmt = (
            update(ProcessingJobORM)
            .where(ProcessingJobORM.id == str(job.job_id))
            .values(
                name=job.name,
                profile=job.profile.to_dict(),
                state=job.state.value,
                last_error=job.last_error,
                last_started_at=job.last_started_at,
                updated_at=job.updated_at,
            )
        )
        self._session.execute(stmt)

    def remove(self, job_id: UUID) -> None:
        stmt = delete(ProcessingJobORM).where(ProcessingJobORM.id == str(job_id))
        self._session.execute(stmt)

    def list_for_project(self, project_id: UUID) -> list[ProcessingJob]:
        stmt = (
            select(ProcessingJobORM)
            .where(ProcessingJobORM.project_id == str(project_id))
            .order_by(ProcessingJobORM.created_at)
        )
        return [_to_job(row) for row in self._session.execute(stmt).scalars()]

    def list_for_camera(self, camera_id: UUID) -> list[ProcessingJob]:
        stmt = (
            select(ProcessingJobORM)
            .where(ProcessingJobORM.camera_id == str(camera_id))
            .order_by(ProcessingJobORM.created_at)
        )
        return [_to_job(row) for row in self._session.execute(stmt).scalars()]


__all__ = ["SqlProcessingJobRepository"]
