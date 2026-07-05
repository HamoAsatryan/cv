"""
identity.infrastructure
-----------------------
The Identity layer's outermost ring: the SQLAlchemy persistence foundation
(``Base``/``Database``/``UnitOfWork``), the ORM models, and the repository
adapters. Only this ring imports SQLAlchemy.
"""

from __future__ import annotations

from identity.infrastructure.database import Base, Database, UnitOfWork
from identity.infrastructure.models import RefreshTokenORM, UserORM
from identity.infrastructure.repositories import (
    SqlRefreshTokenRepository,
    SqlUserRepository,
)

__all__ = [
    "Base",
    "Database",
    "UnitOfWork",
    "UserORM",
    "RefreshTokenORM",
    "SqlUserRepository",
    "SqlRefreshTokenRepository",
]
