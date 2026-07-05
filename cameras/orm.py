"""
cameras/orm.py
--------------
SQLAlchemy ORM model for the Cameras context, mapped against the shared
:class:`~identity.infrastructure.database.Base` so a single ``create_all`` /
Alembic migration covers it alongside the identity/organizations/projects
tables. Camera names are unique within their project (a composite unique
constraint), not globally.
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


class CameraORM(Base):
    """The ``cameras`` table."""

    __tablename__ = "cameras"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_camera_project_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    stream_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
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


__all__ = ["CameraORM"]
