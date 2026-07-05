"""
identity/factory.py
-------------------
The Identity layer's composition entry point.

:func:`build_identity` turns an :class:`~identity.config.IdentityConfig` into an
:class:`IdentityComponents` bundle — the long-lived, thread-safe collaborators
that are safe to construct once and inject everywhere: the database (a session
*factory*), the Argon2 hasher, the JWT/opaque token service, the clock, and the
RBAC permission registry. None of these hold per-request state, so there is no
hidden singleton — the caller owns the one instance it builds.

Per-request, short-lived services (which need a session-bound repository) are
built on demand from the bundle via :meth:`IdentityComponents.authentication_service`
and friends. This keeps the transactional unit of work in the caller while the
wiring lives here (Dependency Inversion; SOLID).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from identity.config import IdentityConfig
from identity.domain.permissions import PermissionRegistry
from identity.infrastructure.database import Database
from identity.infrastructure.repositories import (
    SqlRefreshTokenRepository,
    SqlUserRepository,
)
from identity.ports.clock import Clock
from identity.ports.password_hasher import PasswordHasher
from identity.ports.token_service import TokenService
from identity.security.argon2_hasher import Argon2PasswordHasher
from identity.security.jwt_token_service import JwtTokenService
from identity.security.system_clock import SystemClock
from identity.services.authentication import AuthenticationService
from identity.services.authorization import AuthorizationService
from identity.services.users import UserService


@dataclass(frozen=True, slots=True)
class IdentityComponents:
    """
    The long-lived, injectable Identity collaborators.

    Attributes:
        config: The configuration this bundle was built from.
        database: The shared session factory (owns the engine).
        password_hasher: The Argon2 hasher (stateless, thread-safe).
        token_service: The JWT/opaque token service (stateless, thread-safe).
        clock: The time source.
        permissions: The RBAC role → permission registry.
    """

    config: IdentityConfig
    database: Database
    password_hasher: PasswordHasher
    token_service: TokenService
    clock: Clock
    permissions: PermissionRegistry

    def authentication_service(self, session: Session) -> AuthenticationService:
        """Build an :class:`AuthenticationService` bound to ``session``."""
        return AuthenticationService(
            users=SqlUserRepository(session),
            refresh_tokens=SqlRefreshTokenRepository(session),
            password_hasher=self.password_hasher,
            token_service=self.token_service,
            clock=self.clock,
        )

    def user_service(self, session: Session) -> UserService:
        """Build a :class:`UserService` bound to ``session``."""
        return UserService(
            users=SqlUserRepository(session),
            password_hasher=self.password_hasher,
            clock=self.clock,
        )

    def authorization_service(self) -> AuthorizationService:
        """Build a session-free :class:`AuthorizationService`."""
        return AuthorizationService(self.permissions)


def build_identity(
    config: IdentityConfig | None = None,
    *,
    permissions: PermissionRegistry | None = None,
    password_hasher: PasswordHasher | None = None,
    token_service: TokenService | None = None,
    clock: Clock | None = None,
) -> IdentityComponents:
    """
    Build the Identity components from ``config``.

    Every collaborator can be overridden (for tests or bespoke deployments); the
    defaults are the production adapters. Note this does **not** create the
    database schema — that is the composition/container's responsibility once
    every package's ORM models are imported (so a single ``create_all`` /
    Alembic migration covers users, organizations and projects together).

    Args:
        config: Identity configuration (defaults to
            :meth:`IdentityConfig.from_env`).
        permissions: RBAC registry (defaults to the built-in grants).
        password_hasher: Password hasher (defaults to Argon2 with the config's
            cost parameters).
        token_service: Token service (defaults to the JWT service).
        clock: Time source (defaults to the system clock).

    Returns:
        A ready-to-inject :class:`IdentityComponents`.
    """
    resolved = config if config is not None else IdentityConfig.from_env()
    resolved_clock: Clock = clock if clock is not None else SystemClock()
    hasher = password_hasher if password_hasher is not None else Argon2PasswordHasher(
        time_cost=resolved.argon2_time_cost,
        memory_cost=resolved.argon2_memory_cost,
        parallelism=resolved.argon2_parallelism,
        hash_len=resolved.argon2_hash_len,
        salt_len=resolved.argon2_salt_len,
    )
    tokens = token_service if token_service is not None else JwtTokenService(
        secret=resolved.jwt_secret,
        algorithm=resolved.jwt_algorithm,
        issuer=resolved.jwt_issuer,
        access_ttl_seconds=resolved.access_token_ttl_seconds,
        refresh_ttl_seconds=resolved.refresh_token_ttl_seconds,
        clock=resolved_clock,
    )
    return IdentityComponents(
        config=resolved,
        database=Database(resolved.database_url),
        password_hasher=hasher,
        token_service=tokens,
        clock=resolved_clock,
        permissions=permissions if permissions is not None else PermissionRegistry(),
    )


__all__ = ["IdentityComponents", "build_identity"]
