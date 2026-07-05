"""
identity/domain/entities.py
---------------------------
The Identity domain entities and value objects.

These are framework-free, immutable representations of the domain concepts. The
persistence layer (SQLAlchemy ORM) and the presentation layer (Pydantic
schemas) map *to and from* these types but never leak into them, keeping the
domain the innermost, dependency-free ring of the architecture.

The :class:`User` aggregate owns its credential (``hashed_password``); it is the
authoritative record the authentication service verifies against. The hash is
part of the domain model but is deliberately never projected onto any API
response schema.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from identity.domain.enums import AccountStatus


@dataclass(frozen=True, slots=True)
class User:
    """
    The user aggregate.

    Attributes:
        user_id: Stable unique identity (UUID).
        email: The login identifier; unique and stored normalised (lower-cased).
        hashed_password: The Argon2 password hash. Never serialised to clients.
        full_name: The user's display name.
        status: The account lifecycle status (see :class:`AccountStatus`).
        is_super_admin: Whether this user holds the global super-admin role.
        created_at: UTC creation timestamp.
        updated_at: UTC timestamp of the last mutation.
    """

    user_id: UUID
    email: str
    hashed_password: str
    full_name: str
    status: AccountStatus
    is_super_admin: bool
    created_at: datetime
    updated_at: datetime

    @property
    def is_active(self) -> bool:
        """Whether the account is permitted to authenticate."""
        return self.status.can_authenticate

    def with_status(self, status: AccountStatus, *, now: datetime) -> "User":
        """Return a copy with a new ``status`` and refreshed ``updated_at``."""
        return replace(self, status=status, updated_at=now)

    def with_profile(self, *, full_name: str, now: datetime) -> "User":
        """Return a copy with an updated ``full_name`` and ``updated_at``."""
        return replace(self, full_name=full_name, updated_at=now)

    def with_password(self, hashed_password: str, *, now: datetime) -> "User":
        """Return a copy carrying a new password hash and ``updated_at``."""
        return replace(self, hashed_password=hashed_password, updated_at=now)


@dataclass(frozen=True, slots=True)
class RefreshToken:
    """
    A stored refresh token, tracked so it can be rotated and revoked.

    The raw token is never persisted; only :attr:`token_hash` (a one-way hash of
    the opaque secret) is stored, so a database leak cannot yield usable tokens.

    Attributes:
        token_id: The token record's identity (UUID).
        user_id: The user the token authenticates.
        token_hash: A deterministic hash of the opaque refresh secret.
        issued_at: UTC issue time.
        expires_at: UTC expiry time.
        revoked: Whether the token has been explicitly invalidated (logout /
            rotation).
    """

    token_id: UUID
    user_id: UUID
    token_hash: str
    issued_at: datetime
    expires_at: datetime
    revoked: bool

    def is_usable(self, *, now: datetime) -> bool:
        """Whether the token is neither revoked nor expired at ``now``."""
        return (not self.revoked) and now < self.expires_at


__all__ = ["User", "RefreshToken"]
