"""
identity/ports/repositories.py
------------------------------
The persistence ports for the Identity aggregates: :class:`UserRepository` and
:class:`RefreshTokenRepository`.

The services depend only on these abstractions, expressed purely in domain
terms (:class:`~identity.domain.entities.User`,
:class:`~identity.domain.entities.RefreshToken`, ``UUID``). The SQLAlchemy
adapters implement them; no service ever imports SQLAlchemy or sees a
``Session``. This is the seam that lets the storage backend change (or be
faked in tests) without touching a use case.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from identity.domain.entities import RefreshToken, User


class UserRepository(ABC):
    """Persists and retrieves the :class:`~identity.domain.entities.User` aggregate."""

    @abstractmethod
    def add(self, user: User) -> None:
        """Persist a new user. The caller guarantees the email is unique."""
        raise NotImplementedError

    @abstractmethod
    def get(self, user_id: UUID) -> User | None:
        """Return the user with ``user_id``, or ``None`` if absent."""
        raise NotImplementedError

    @abstractmethod
    def get_by_email(self, email: str) -> User | None:
        """Return the user with the (normalised) ``email``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def exists_by_email(self, email: str) -> bool:
        """Return whether a user with the (normalised) ``email`` exists."""
        raise NotImplementedError

    @abstractmethod
    def update(self, user: User) -> None:
        """Persist mutations to an existing user (matched by ``user_id``)."""
        raise NotImplementedError


class RefreshTokenRepository(ABC):
    """Persists and retrieves :class:`~identity.domain.entities.RefreshToken` records."""

    @abstractmethod
    def add(self, token: RefreshToken) -> None:
        """Persist a newly issued refresh token."""
        raise NotImplementedError

    @abstractmethod
    def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Return the token whose stored hash equals ``token_hash``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def revoke(self, token_id: UUID) -> None:
        """Mark the token with ``token_id`` as revoked (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def revoke_all_for_user(self, user_id: UUID) -> int:
        """
        Revoke every outstanding token for ``user_id`` (e.g. global logout).

        Returns the number of tokens revoked.
        """
        raise NotImplementedError


__all__ = ["UserRepository", "RefreshTokenRepository"]
