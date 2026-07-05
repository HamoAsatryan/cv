"""
processing/orm.py
-----------------
SQLAlchemy ORM model for the Processing context, mapped against the shared
:class:`~identity.infrastructure.database.Base` so a single ``create_all`` /
Alembic migration covers it alongside the identity/organizations/projects/cameras
tables. A job is attached to exactly one camera (a foreign key), and job names are
unique within their project (a composite unique constraint), not globally.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from identity.infrastructure.database import Base


class ProcessingJobORM(Base):
    """The ``processing_jobs`` table."""

    __tablename__ = "processing_jobs"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "name", name="uq_processing_job_project_name"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    camera_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("cameras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    profile: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    last_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


__all__ = ["ProcessingJobORM"]
