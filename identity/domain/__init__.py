"""
identity.domain
---------------
The dependency-free innermost ring of the Identity layer: enumerations, the
RBAC permission model, and the entities/value objects. Nothing here imports a
framework, a driver, or an adapter.
"""

from __future__ import annotations

from identity.domain.entities import RefreshToken, User
from identity.domain.enums import AccountStatus, Role
from identity.domain.permissions import (
    ALL_PERMISSIONS,
    Permission,
    PermissionRegistry,
)

__all__ = [
    "User",
    "RefreshToken",
    "Role",
    "AccountStatus",
    "Permission",
    "PermissionRegistry",
    "ALL_PERMISSIONS",
]
