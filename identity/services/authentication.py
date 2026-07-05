"""
identity/services/authentication.py
-----------------------------------
The :class:`AuthenticationService` — the use cases that answer *"who are you?"*:
registration, login, token refresh, and logout.

The service is a pure application-layer orchestrator. It depends only on the
Identity ports (:class:`~identity.ports.repositories.UserRepository`,
:class:`~identity.ports.repositories.RefreshTokenRepository`,
:class:`~identity.ports.password_hasher.PasswordHasher`,
:class:`~identity.ports.token_service.TokenService`,
:class:`~identity.ports.clock.Clock`), never on a framework or a driver, and it
holds no session — the repositories it is given are bound to the caller's unit
of work, which owns the transaction boundary.

Security properties:

* passwords are only ever stored Argon2-hashed; a wrong password is
  indistinguishable (same ``InvalidCredentialsError``) from an unknown email,
  so the endpoint does not leak which accounts exist;
* refresh tokens are opaque, stored hashed, **rotated** on every refresh, and
  revoked on logout, limiting the blast radius of a stolen token.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from identity.domain.entities import RefreshToken, User
from identity.domain.enums import AccountStatus
from identity.errors import (
    AccountDisabledError,
    InvalidCredentialsError,
    InvalidTokenError,
    UserAlreadyExistsError,
)
from identity.ports.clock import Clock
from identity.ports.password_hasher import PasswordHasher
from identity.ports.repositories import RefreshTokenRepository, UserRepository
from identity.ports.token_service import TokenService


def normalise_email(email: str) -> str:
    """Return the canonical storage/login form of an email (trimmed, lower-cased)."""
    return email.strip().lower()


@dataclass(frozen=True, slots=True)
class AuthenticatedSession:
    """
    The credentials issued by a successful login or refresh.

    Attributes:
        access_token: The signed JWT access token.
        refresh_token: The opaque refresh secret (returned to the client once).
        token_type: Always ``"bearer"``.
        expires_in: Access-token lifetime in seconds.
        user: The authenticated user (for the caller to project as it sees fit).
    """

    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int
    user: User


class AuthenticationService:
    """Registration, login, refresh, and logout use cases."""

    def __init__(
        self,
        *,
        users: UserRepository,
        refresh_tokens: RefreshTokenRepository,
        password_hasher: PasswordHasher,
        token_service: TokenService,
        clock: Clock,
    ) -> None:
        self._users = users
        self._refresh_tokens = refresh_tokens
        self._hasher = password_hasher
        self._tokens = token_service
        self._clock = clock

    # ── Registration ──────────────────────────────────────────────────────
    def register(
        self, *, email: str, password: str, full_name: str = ""
    ) -> User:
        """
        Create a new active user.

        Raises:
            UserAlreadyExistsError: The email is already registered.
        """
        normalised = normalise_email(email)
        if self._users.exists_by_email(normalised):
            raise UserAlreadyExistsError(
                f"a user with email {normalised!r} already exists"
            )
        now = self._clock.now()
        user = User(
            user_id=uuid4(),
            email=normalised,
            hashed_password=self._hasher.hash(password),
            full_name=full_name.strip(),
            status=AccountStatus.ACTIVE,
            is_super_admin=False,
            created_at=now,
            updated_at=now,
        )
        self._users.add(user)
        return user

    # ── Login ─────────────────────────────────────────────────────────────
    def login(self, *, email: str, password: str) -> AuthenticatedSession:
        """
        Verify credentials and issue an access/refresh token pair.

        Raises:
            InvalidCredentialsError: Unknown email or wrong password (the two
                are intentionally indistinguishable to the caller).
            AccountDisabledError: The account exists but is not active.
        """
        user = self._users.get_by_email(normalise_email(email))
        if user is None or not self._hasher.verify(password, user.hashed_password):
            raise InvalidCredentialsError("invalid email or password")
        if not user.is_active:
            raise AccountDisabledError("this account is not active")

        # Transparently upgrade the stored hash if parameters have changed.
        if self._hasher.needs_rehash(user.hashed_password):
            user = user.with_password(
                self._hasher.hash(password), now=self._clock.now()
            )
            self._users.update(user)

        return self._issue_session(user)

    # ── Refresh ───────────────────────────────────────────────────────────
    def refresh(self, *, refresh_token: str) -> AuthenticatedSession:
        """
        Exchange a valid refresh token for a fresh session, rotating the token.

        The presented token is revoked and a brand-new refresh token is issued,
        so a captured token can be used at most once before detection.

        Raises:
            InvalidTokenError: The token is unknown, revoked, or expired.
            AccountDisabledError: The owning account is no longer active.
        """
        token_hash = self._tokens.hash_refresh_token(refresh_token)
        stored = self._refresh_tokens.get_by_hash(token_hash)
        now = self._clock.now()
        if stored is None or not stored.is_usable(now=now):
            raise InvalidTokenError("refresh token is invalid or expired")

        user = self._users.get(stored.user_id)
        if user is None:
            raise InvalidTokenError("refresh token is invalid or expired")
        if not user.is_active:
            raise AccountDisabledError("this account is not active")

        self._refresh_tokens.revoke(stored.token_id)
        return self._issue_session(user)

    # ── Logout ────────────────────────────────────────────────────────────
    def logout(self, *, refresh_token: str) -> None:
        """
        Revoke a single refresh token (idempotent).

        A logout never fails for an unknown/already-revoked token — the desired
        end state (that token is unusable) is reached regardless.
        """
        token_hash = self._tokens.hash_refresh_token(refresh_token)
        stored = self._refresh_tokens.get_by_hash(token_hash)
        if stored is not None:
            self._refresh_tokens.revoke(stored.token_id)

    def logout_all(self, *, user_id: UUID) -> int:
        """Revoke every outstanding refresh token for a user; return the count."""
        return self._refresh_tokens.revoke_all_for_user(user_id)

    # ── Internals ─────────────────────────────────────────────────────────
    def _issue_session(self, user: User) -> AuthenticatedSession:
        """Mint an access token and a fresh (stored) refresh token for ``user``."""
        access_token, _claims = self._tokens.issue_access_token(
            subject=user.user_id,
            email=user.email,
            is_super_admin=user.is_super_admin,
        )
        issued = self._tokens.issue_refresh_token(subject=user.user_id)
        self._refresh_tokens.add(
            RefreshToken(
                token_id=issued.token_id,
                user_id=user.user_id,
                token_hash=issued.token_hash,
                issued_at=issued.issued_at,
                expires_at=issued.expires_at,
                revoked=False,
            )
        )
        return AuthenticatedSession(
            access_token=access_token,
            refresh_token=issued.raw_token,
            token_type="bearer",
            expires_in=self._tokens.access_token_ttl_seconds,
            user=user,
        )


__all__ = ["AuthenticationService", "AuthenticatedSession", "normalise_email"]
