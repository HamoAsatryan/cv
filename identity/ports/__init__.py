"""
identity.ports
--------------
The Identity layer's abstractions (ports). Services depend on these interfaces;
adapters (Argon2, JWT, SQLAlchemy) implement them. This is where Dependency
Inversion is expressed: the stable core defines the contracts, and volatile
infrastructure conforms to them.
"""

from __future__ import annotations

from identity.ports.clock import Clock
from identity.ports.password_hasher import PasswordHasher
from identity.ports.repositories import RefreshTokenRepository, UserRepository
from identity.ports.token_service import (
    AccessTokenClaims,
    IssuedRefreshToken,
    TokenService,
)

__all__ = [
    "Clock",
    "PasswordHasher",
    "TokenService",
    "AccessTokenClaims",
    "IssuedRefreshToken",
    "UserRepository",
    "RefreshTokenRepository",
]
