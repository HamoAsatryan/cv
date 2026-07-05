"""
zones/permissions.py
--------------------
The Zones context's RBAC vocabulary and its role grants.

Following the Open/Closed design of :mod:`identity.domain.permissions`, a zone
permission is an opaque ``"zone:action"`` string, and the role → permission
grants are *registered into an injected*
:class:`~identity.domain.permissions.PermissionRegistry` rather than baked into
the identity layer. Because a zone is authorized through its owning camera's
project scope, :func:`default_zone_registry` layers the zone grants *on top of*
the camera registry, so a deployment that serves both cameras and zones has one
registry with both vocabularies.

Grants (least-privilege):

* ``SUPER_ADMIN`` / ``ORG_ADMIN`` / ``MANAGER`` — full zone control.
* ``OPERATOR`` — read only (operators run cameras; editing store geometry is a
  configuration task reserved for managers/admins).
* ``VIEWER`` — read only.
"""

from __future__ import annotations

from identity.domain.enums import Role
from identity.domain.permissions import Permission, PermissionRegistry

from cameras.permissions import register_camera_permissions

# ── Zone permission vocabulary ──────────────────────────────────────────────
ZONE_CREATE: Permission = "zone:create"
ZONE_READ: Permission = "zone:read"
ZONE_UPDATE: Permission = "zone:update"
ZONE_DELETE: Permission = "zone:delete"

#: Every zone permission (used for the admin/manager grants and validation).
ALL_ZONE_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        ZONE_CREATE,
        ZONE_READ,
        ZONE_UPDATE,
        ZONE_DELETE,
    }
)


def register_zone_permissions(registry: PermissionRegistry) -> PermissionRegistry:
    """
    Grant the zone permissions to the built-in roles on ``registry``.

    Returns the same registry so calls can be chained. Idempotent: granting an
    already-present permission is a no-op.
    """
    registry.grant(Role.SUPER_ADMIN, *ALL_ZONE_PERMISSIONS)
    registry.grant(Role.ORG_ADMIN, *ALL_ZONE_PERMISSIONS)
    registry.grant(Role.MANAGER, *ALL_ZONE_PERMISSIONS)
    registry.grant(Role.OPERATOR, ZONE_READ)
    registry.grant(Role.VIEWER, ZONE_READ)
    return registry


def default_zone_registry() -> PermissionRegistry:
    """
    Return a fresh :class:`PermissionRegistry` with camera *and* zone grants.

    Zones are authorized through their owning camera's project scope, so the
    registry carries both vocabularies for a combined deployment.
    """
    return register_zone_permissions(register_camera_permissions(PermissionRegistry()))


__all__ = [
    "ZONE_CREATE",
    "ZONE_READ",
    "ZONE_UPDATE",
    "ZONE_DELETE",
    "ALL_ZONE_PERMISSIONS",
    "register_zone_permissions",
    "default_zone_registry",
]
