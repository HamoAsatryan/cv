"""
identity/infrastructure/models.py
---------------------------------
SQLAlchemy ORM models for the Identity aggregates.

These classes are the *persistence model*, deliberately separate from the
framework-free domain entities in :mod:`identity.domain.entities`. The
repositories map between the two, so a schema change never forces a domain
change and vice versa. UUIDs are stored as 36-char strings for portability
across SQLite and PostgreSQL; timestamps are timezone-aware UTC.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from identity.infrastructure.database import Base


class UserORM(Base):
    """The ``users`` table: the persisted user aggregate."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(
        String(320), unique=True, index=True, nullable=False
    )
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    is_super_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    refresh_tokens: Mapped[list["RefreshTokenORM"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class RefreshTokenORM(Base):
    """The ``refresh_tokens`` table: hashed, revocable refresh tokens."""

    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(
        String(128), unique=True, index=True, nullable=False
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    user: Mapped["UserORM"] = relationship(back_populates="refresh_tokens")


__all__ = ["UserORM", "RefreshTokenORM"]
