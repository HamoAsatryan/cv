"""
zones/orm.py
------------
SQLAlchemy ORM model for the Zones context, mapped against the shared
:class:`~identity.infrastructure.database.Base` so a single ``create_all`` /
Alembic migration covers it alongside the identity/projects/cameras tables. Zone
names are unique within their camera (a composite unique constraint), not
globally. The polygon geometry is persisted as a JSON array of ``{"x", "y"}``
points.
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


class ZoneORM(Base):
    """The ``zones`` table."""

    __tablename__ = "zones"
    __table_args__ = (
        UniqueConstraint("camera_id", "name", name="uq_zone_camera_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    camera_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("cameras.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    shape: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    polygon: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


__all__ = ["ZoneORM"]
