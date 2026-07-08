"""
video_analysis/repository.py
----------------------------
The SQLAlchemy adapter implementing the Video Analysis persistence port, bound to
a request session and mapping ORM rows to the framework-free
:class:`~video_analysis.domain.UploadedVideo` aggregate (and back).
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from identity.infrastructure.mapping import ensure_utc

from video_analysis.domain import UploadedVideo, VideoMetadata, VideoStatus
from video_analysis.orm import UploadedVideoORM
from video_analysis.ports import UploadedVideoRepository


def _to_domain(row: UploadedVideoORM) -> UploadedVideo:
    return UploadedVideo(
        video_id=UUID(row.id),
        project_id=UUID(row.project_id),
        camera_id=UUID(row.camera_id),
        job_id=UUID(row.job_id),
        original_filename=row.original_filename,
        stored_filename=row.stored_filename,
        path=row.path,
        metadata=VideoMetadata.from_dict(dict(row.metadata_json)),
        status=VideoStatus(row.status),
        frames_processed=row.frames_processed,
        events_published=row.events_published,
        last_error=row.last_error,
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
        started_at=(
            ensure_utc(row.started_at) if row.started_at is not None else None
        ),
        completed_at=(
            ensure_utc(row.completed_at) if row.completed_at is not None else None
        ),
    )


class SqlUploadedVideoRepository(UploadedVideoRepository):
    """A SQLAlchemy-backed uploaded-video repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, video: UploadedVideo) -> None:
        self._session.add(
            UploadedVideoORM(
                id=str(video.video_id),
                project_id=str(video.project_id),
                camera_id=str(video.camera_id),
                job_id=str(video.job_id),
                original_filename=video.original_filename,
                stored_filename=video.stored_filename,
                path=video.path,
                metadata_json=video.metadata.to_dict(),
                status=video.status.value,
                frames_processed=video.frames_processed,
                events_published=video.events_published,
                last_error=video.last_error,
                created_at=video.created_at,
                updated_at=video.updated_at,
                started_at=video.started_at,
                completed_at=video.completed_at,
            )
        )
        self._session.flush()

    def get(self, video_id: UUID) -> UploadedVideo | None:
        row = self._session.get(UploadedVideoORM, str(video_id))
        return _to_domain(row) if row is not None else None

    def update(self, video: UploadedVideo) -> None:
        stmt = (
            update(UploadedVideoORM)
            .where(UploadedVideoORM.id == str(video.video_id))
            .values(
                metadata_json=video.metadata.to_dict(),
                status=video.status.value,
                frames_processed=video.frames_processed,
                events_published=video.events_published,
                last_error=video.last_error,
                updated_at=video.updated_at,
                started_at=video.started_at,
                completed_at=video.completed_at,
            )
        )
        self._session.execute(stmt)

    def remove(self, video_id: UUID) -> None:
        stmt = delete(UploadedVideoORM).where(
            UploadedVideoORM.id == str(video_id)
        )
        self._session.execute(stmt)

    def list_for_project(self, project_id: UUID) -> list[UploadedVideo]:
        stmt = (
            select(UploadedVideoORM)
            .where(UploadedVideoORM.project_id == str(project_id))
            .order_by(UploadedVideoORM.created_at)
        )
        return [_to_domain(row) for row in self._session.execute(stmt).scalars()]


__all__ = ["SqlUploadedVideoRepository"]
