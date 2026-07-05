"""
identity/infrastructure/repositories.py
---------------------------------------
SQLAlchemy adapters implementing the Identity persistence ports.

Each adapter is constructed with a live :class:`~sqlalchemy.orm.Session` (owned
by the request's unit of work) and maps between the ORM models and the domain
entities. Driver-level integrity failures are translated into the Identity
domain exception hierarchy at this boundary, so nothing above ever imports
SQLAlchemy or catches a ``sqlalchemy`` error.
"""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError as SqlIntegrityError
from sqlalchemy.orm import Session

from identity.domain.entities import RefreshToken, User
from identity.domain.enums import AccountStatus
from identity.errors import UserAlreadyExistsError
from identity.infrastructure.mapping import ensure_utc
from identity.infrastructure.models import RefreshTokenORM, UserORM
from identity.ports.repositories import RefreshTokenRepository, UserRepository


def _to_user(row: UserORM) -> User:
    """Map a :class:`UserORM` row onto the domain :class:`User`."""
    return User(
        user_id=UUID(row.id),
        email=row.email,
        hashed_password=row.hashed_password,
        full_name=row.full_name,
        status=AccountStatus(row.status),
        is_super_admin=row.is_super_admin,
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
    )


def _to_refresh_token(row: RefreshTokenORM) -> RefreshToken:
    """Map a :class:`RefreshTokenORM` row onto the domain :class:`RefreshToken`."""
    return RefreshToken(
        token_id=UUID(row.id),
        user_id=UUID(row.user_id),
        token_hash=row.token_hash,
        issued_at=ensure_utc(row.issued_at),
        expires_at=ensure_utc(row.expires_at),
        revoked=row.revoked,
    )


class SqlUserRepository(UserRepository):
    """A SQLAlchemy-backed :class:`~identity.ports.repositories.UserRepository`."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, user: User) -> None:
        self._session.add(
            UserORM(
                id=str(user.user_id),
                email=user.email,
                hashed_password=user.hashed_password,
                full_name=user.full_name,
                status=user.status.value,
                is_super_admin=user.is_super_admin,
                created_at=user.created_at,
                updated_at=user.updated_at,
            )
        )
        try:
            self._session.flush()
        except SqlIntegrityError as exc:
            self._session.rollback()
            raise UserAlreadyExistsError(
                f"a user with email {user.email!r} already exists"
            ) from exc

    def get(self, user_id: UUID) -> User | None:
        row = self._session.get(UserORM, str(user_id))
        return _to_user(row) if row is not None else None

    def get_by_email(self, email: str) -> User | None:
        stmt = select(UserORM).where(UserORM.email == email.strip().lower())
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_user(row) if row is not None else None

    def exists_by_email(self, email: str) -> bool:
        stmt = select(UserORM.id).where(UserORM.email == email.strip().lower())
        return self._session.execute(stmt).first() is not None

    def update(self, user: User) -> None:
        stmt = (
            update(UserORM)
            .where(UserORM.id == str(user.user_id))
            .values(
                email=user.email,
                hashed_password=user.hashed_password,
                full_name=user.full_name,
                status=user.status.value,
                is_super_admin=user.is_super_admin,
                updated_at=user.updated_at,
            )
        )
        self._session.execute(stmt)


class SqlRefreshTokenRepository(RefreshTokenRepository):
    """A SQLAlchemy-backed refresh-token repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, token: RefreshToken) -> None:
        self._session.add(
            RefreshTokenORM(
                id=str(token.token_id),
                user_id=str(token.user_id),
                token_hash=token.token_hash,
                issued_at=token.issued_at,
                expires_at=token.expires_at,
                revoked=token.revoked,
            )
        )
        self._session.flush()

    def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        stmt = select(RefreshTokenORM).where(
            RefreshTokenORM.token_hash == token_hash
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_refresh_token(row) if row is not None else None

    def revoke(self, token_id: UUID) -> None:
        stmt = (
            update(RefreshTokenORM)
            .where(RefreshTokenORM.id == str(token_id))
            .values(revoked=True)
        )
        self._session.execute(stmt)

    def revoke_all_for_user(self, user_id: UUID) -> int:
        stmt = (
            update(RefreshTokenORM)
            .where(
                RefreshTokenORM.user_id == str(user_id),
                RefreshTokenORM.revoked.is_(False),
            )
            .values(revoked=True)
        )
        result = self._session.execute(stmt)
        # UPDATE statements yield a CursorResult exposing the affected row count.
        return int(cast("Any", result).rowcount or 0)


__all__ = ["SqlUserRepository", "SqlRefreshTokenRepository"]
