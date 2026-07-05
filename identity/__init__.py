"""
identity
--------
The Identity layer: authentication, authorization (RBAC), and user management —
the foundation of the commercial multi-tenant product.

It is a **completely separate** Clean Architecture layer. It does not import or
modify any frozen platform subsystem (analytics, storage, business, dashboard,
recommendation, composition, or the analytics REST API); those depend on it
never, and it depends on them never. Consumers reach the layer only through this
facade and receive the abstractions, wired by :func:`build_identity`.

Rings (innermost → outermost):

* ``identity.domain``    — entities, enums, RBAC permission model (no deps)
* ``identity.ports``     — abstractions (hasher, tokens, repositories, clock)
* ``identity.services``  — use cases (authentication, authorization, users)
* ``identity.security``  — Argon2 / JWT / clock adapters
* ``identity.infrastructure`` — SQLAlchemy database, ORM, repositories
* ``identity.factory``   — composition of the above into ``IdentityComponents``
"""

from __future__ import annotations

from identity.config import IdentityConfig
from identity.domain.entities import RefreshToken, User
from identity.domain.enums import AccountStatus, Role
from identity.domain.permissions import (
    ALL_PERMISSIONS,
    Permission,
    PermissionRegistry,
)
from identity.errors import (
    AccountDisabledError,
    AuthenticationError,
    AuthorizationError,
    ExpiredTokenError,
    IdentityConfigurationError,
    IdentityError,
    InvalidCredentialsError,
    InvalidTokenError,
    TokenError,
    UserAlreadyExistsError,
    UserNotFoundError,
)
from identity.factory import IdentityComponents, build_identity
from identity.ports.clock import Clock
from identity.ports.password_hasher import PasswordHasher
from identity.ports.repositories import RefreshTokenRepository, UserRepository
from identity.ports.token_service import (
    AccessTokenClaims,
    IssuedRefreshToken,
    TokenService,
)
from identity.services.authentication import (
    AuthenticatedSession,
    AuthenticationService,
    normalise_email,
)
from identity.services.authorization import AuthorizationService
from identity.services.users import UserService

__all__ = [
    # Config
    "IdentityConfig",
    # Domain
    "User",
    "RefreshToken",
    "Role",
    "AccountStatus",
    "Permission",
    "PermissionRegistry",
    "ALL_PERMISSIONS",
    # Errors
    "IdentityError",
    "AuthenticationError",
    "InvalidCredentialsError",
    "AccountDisabledError",
    "TokenError",
    "InvalidTokenError",
    "ExpiredTokenError",
    "AuthorizationError",
    "UserNotFoundError",
    "UserAlreadyExistsError",
    "IdentityConfigurationError",
    # Ports
    "Clock",
    "PasswordHasher",
    "TokenService",
    "AccessTokenClaims",
    "IssuedRefreshToken",
    "UserRepository",
    "RefreshTokenRepository",
    # Services
    "AuthenticationService",
    "AuthenticatedSession",
    "AuthorizationService",
    "UserService",
    "normalise_email",
    # Composition
    "IdentityComponents",
    "build_identity",
]
