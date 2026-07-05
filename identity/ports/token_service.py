"""
identity/ports/token_service.py
-------------------------------
The :class:`TokenService` port plus its value objects.

Authentication issues two kinds of credential:

* a short-lived **JWT access token** — stateless, signed, carrying the caller's
  identity claims so every request can be authorised without a database round
  trip;
* a long-lived **opaque refresh token** — a high-entropy random secret whose
  hash is stored server-side, exchanged for a fresh access token and rotated on
  each use.

The service depends on this abstraction rather than on ``PyJWT`` / ``secrets``
directly, so the token scheme can evolve (RS256, a different opaque format)
without changing the authentication service.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """
    The decoded, verified claims carried by an access token.

    Attributes:
        subject: The authenticated user's id (the JWT ``sub`` claim).
        email: The user's email, echoed for convenience/audit.
        is_super_admin: Whether the principal holds the global super-admin role.
        issued_at: UTC issue time (``iat``).
        expires_at: UTC expiry time (``exp``).
        token_id: The token's unique id (``jti``), for auditing/revocation.
    """

    subject: UUID
    email: str
    is_super_admin: bool
    issued_at: datetime
    expires_at: datetime
    token_id: UUID


@dataclass(frozen=True, slots=True)
class IssuedRefreshToken:
    """
    A freshly minted refresh token: the raw secret to hand to the client plus
    the server-side metadata to persist.

    Attributes:
        raw_token: The opaque secret returned to the client exactly once.
        token_hash: The deterministic hash to store (never the raw secret).
        token_id: The record identity (UUID).
        issued_at: UTC issue time.
        expires_at: UTC expiry time.
    """

    raw_token: str
    token_hash: str
    token_id: UUID
    issued_at: datetime
    expires_at: datetime


class TokenService(ABC):
    """Issues and verifies access tokens and issues/hashes refresh tokens."""

    @abstractmethod
    def issue_access_token(
        self, *, subject: UUID, email: str, is_super_admin: bool
    ) -> tuple[str, AccessTokenClaims]:
        """
        Mint a signed access token for a user.

        Returns the encoded token string together with the claims it carries
        (so the caller can report the expiry without re-decoding).
        """
        raise NotImplementedError

    @abstractmethod
    def decode_access_token(self, token: str) -> AccessTokenClaims:
        """
        Verify and decode an access token.

        Raises:
            InvalidTokenError: The token is malformed, has a bad signature, or
                is not an access token.
            ExpiredTokenError: The token is well-formed but expired.
        """
        raise NotImplementedError

    @abstractmethod
    def issue_refresh_token(self, *, subject: UUID) -> IssuedRefreshToken:
        """Generate a new opaque refresh token and its storable hash."""
        raise NotImplementedError

    @abstractmethod
    def hash_refresh_token(self, raw_token: str) -> str:
        """Return the deterministic storage hash for a raw refresh token."""
        raise NotImplementedError

    @property
    @abstractmethod
    def access_token_ttl_seconds(self) -> int:
        """The access-token lifetime in seconds (for the ``expires_in`` field)."""
        raise NotImplementedError


__all__ = [
    "AccessTokenClaims",
    "IssuedRefreshToken",
    "TokenService",
]
