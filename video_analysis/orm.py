"""
video_analysis/orm.py
---------------------
SQLAlchemy ORM model for the Video Analysis context, mapped against the shared
:class:`~identity.infrastructure.database.Base` so a single ``create_all`` /
Alembic migration covers it alongside the identity/organizations/projects/cameras
tables.

An uploaded video belongs to exactly one project (a foreign key). It records the
identities of the *temporary* camera and processing run used to analyse it, but
those are deliberately **not** foreign keys: the temporary camera lives in memory
only for the duration of a run and is never persisted to the cameras table, so it
never appears among a project's permanent cameras.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from identity.infrastructure.database import Base


class UploadedVideoORM(Base):
    """The ``uploaded_videos`` table."""

    __tablename__ = "uploaded_videos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    camera_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(1024), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(1024), nullable=False)
    path: Mapped[str] = mapped_column(String(2048), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSON, nullable=False, default=dict
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    frames_processed: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    events_published: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    last_error: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


__all__ = ["UploadedVideoORM"]
