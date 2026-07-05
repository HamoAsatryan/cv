"""
identity/security/jwt_token_service.py
--------------------------------------
The default :class:`~identity.ports.token_service.TokenService` adapter.

* **Access tokens** are stateless JWTs signed with HMAC (``HS256`` by default).
  They carry the standard registered claims (``sub``, ``iat``, ``exp``, ``jti``,
  ``iss``) plus ``email`` and ``is_super_admin`` and a private ``typ`` claim
  pinned to ``"access"`` so a refresh token can never be replayed as an access
  token.
* **Refresh tokens** are high-entropy opaque secrets (``secrets.token_urlsafe``).
  Only an HMAC of the secret is ever stored, so a database disclosure cannot
  yield usable tokens. Rotation and revocation are handled by the repository.

This adapter is the sole importer of ``PyJWT``; callers depend only on the
``TokenService`` port, so the token format is a swappable detail. Every
``PyJWT`` failure is translated into the Identity token-error hierarchy.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import jwt

from identity.errors import ExpiredTokenError, InvalidTokenError
from identity.ports.clock import Clock
from identity.ports.token_service import (
    AccessTokenClaims,
    IssuedRefreshToken,
    TokenService,
)
from identity.security.system_clock import SystemClock

#: The private claim marking an access token, guarding against token confusion.
_ACCESS_TOKEN_TYPE: str = "access"

#: Bytes of entropy in an opaque refresh token secret.
_REFRESH_TOKEN_BYTES: int = 48


class JwtTokenService(TokenService):
    """
    Issues/verifies HMAC-signed JWT access tokens and opaque refresh tokens.

    Args:
        secret: The HMAC signing/hashing secret.
        algorithm: The JWT signing algorithm (``HS256`` by default).
        issuer: The ``iss`` claim value; also verified on decode.
        access_ttl_seconds: Access-token lifetime.
        refresh_ttl_seconds: Refresh-token lifetime.
        clock: The time source used for refresh-token issue/expiry so that
            issuance and the authentication service's expiry check share one
            clock. Access-token ``iat``/``exp`` use real wall-clock time because
            ``PyJWT`` validates ``exp`` against the real system clock.
    """

    def __init__(
        self,
        *,
        secret: str,
        algorithm: str = "HS256",
        issuer: str,
        access_ttl_seconds: int,
        refresh_ttl_seconds: int,
        clock: Clock | None = None,
    ) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self._issuer = issuer
        self._access_ttl = access_ttl_seconds
        self._refresh_ttl = refresh_ttl_seconds
        self._clock: Clock = clock if clock is not None else SystemClock()

    @property
    def access_token_ttl_seconds(self) -> int:
        return self._access_ttl

    # ── Access tokens ──────────────────────────────────────────────────────
    def issue_access_token(
        self, *, subject: UUID, email: str, is_super_admin: bool
    ) -> tuple[str, AccessTokenClaims]:
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=self._access_ttl)
        token_id = uuid4()
        payload: dict[str, Any] = {
            "sub": str(subject),
            "email": email,
            "is_super_admin": is_super_admin,
            "typ": _ACCESS_TOKEN_TYPE,
            "iss": self._issuer,
            "iat": int(now.timestamp()),
            "exp": int(expires_at.timestamp()),
            "jti": str(token_id),
        }
        token = jwt.encode(payload, self._secret, algorithm=self._algorithm)
        claims = AccessTokenClaims(
            subject=subject,
            email=email,
            is_super_admin=is_super_admin,
            issued_at=now.replace(microsecond=0),
            expires_at=expires_at.replace(microsecond=0),
            token_id=token_id,
        )
        return token, claims

    def decode_access_token(self, token: str) -> AccessTokenClaims:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[self._algorithm],
                issuer=self._issuer,
                options={"require": ["exp", "iat", "sub", "jti"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise ExpiredTokenError("access token has expired") from exc
        except jwt.InvalidTokenError as exc:
            raise InvalidTokenError(f"invalid access token: {exc}") from exc

        if payload.get("typ") != _ACCESS_TOKEN_TYPE:
            raise InvalidTokenError("token is not an access token")
        return self._claims_from_payload(payload)

    @staticmethod
    def _claims_from_payload(payload: dict[str, Any]) -> AccessTokenClaims:
        """Validate and project a decoded JWT payload onto typed claims."""
        try:
            subject = UUID(str(payload["sub"]))
            token_id = UUID(str(payload["jti"]))
            email = str(payload.get("email", ""))
            is_super_admin = bool(payload.get("is_super_admin", False))
            issued_at = datetime.fromtimestamp(
                int(payload["iat"]), tz=timezone.utc
            )
            expires_at = datetime.fromtimestamp(
                int(payload["exp"]), tz=timezone.utc
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise InvalidTokenError(f"malformed token claims: {exc}") from exc
        return AccessTokenClaims(
            subject=subject,
            email=email,
            is_super_admin=is_super_admin,
            issued_at=issued_at,
            expires_at=expires_at,
            token_id=token_id,
        )

    # ── Refresh tokens ─────────────────────────────────────────────────────
    def issue_refresh_token(self, *, subject: UUID) -> IssuedRefreshToken:
        # Use the injected clock so issuance and the auth service's is_usable
        # expiry check share exactly one time source.
        now = self._clock.now()
        raw_token = secrets.token_urlsafe(_REFRESH_TOKEN_BYTES)
        return IssuedRefreshToken(
            raw_token=raw_token,
            token_hash=self.hash_refresh_token(raw_token),
            token_id=uuid4(),
            issued_at=now.replace(microsecond=0),
            expires_at=(now + timedelta(seconds=self._refresh_ttl)).replace(
                microsecond=0
            ),
        )

    def hash_refresh_token(self, raw_token: str) -> str:
        digest = hmac.new(
            self._secret.encode("utf-8"),
            raw_token.encode("utf-8"),
            hashlib.sha256,
        )
        return digest.hexdigest()


__all__ = ["JwtTokenService"]
