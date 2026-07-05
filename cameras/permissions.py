"""
cameras/permissions.py
-----------------------
The Cameras context's RBAC vocabulary and its role grants.

Following the Open/Closed design of :mod:`identity.domain.permissions`, a camera
permission is an opaque ``"camera:action"`` string, and the role → permission
grants are *registered into an injected*
:class:`~identity.domain.permissions.PermissionRegistry` rather than baked into
the identity layer. This is the whole point of the extensible registry: the
Camera module adds its own capabilities without modifying any frozen identity
code.

Grants (least-privilege):

* ``SUPER_ADMIN`` / ``ORG_ADMIN`` / ``MANAGER`` — full camera control.
* ``OPERATOR`` — read plus operational control (start/stop/restart), but may not
  create, reconfigure, or delete cameras.
* ``VIEWER`` — read only.
"""

from __future__ import annotations

from identity.domain.enums import Role
from identity.domain.permissions import Permission, PermissionRegistry

# ── Camera permission vocabulary ────────────────────────────────────────────
CAMERA_CREATE: Permission = "camera:create"
CAMERA_READ: Permission = "camera:read"
CAMERA_UPDATE: Permission = "camera:update"
CAMERA_DELETE: Permission = "camera:delete"
CAMERA_START: Permission = "camera:start"
CAMERA_STOP: Permission = "camera:stop"
CAMERA_RESTART: Permission = "camera:restart"

#: Every camera permission (used for the admin/manager grants and validation).
ALL_CAMERA_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        CAMERA_CREATE,
        CAMERA_READ,
        CAMERA_UPDATE,
        CAMERA_DELETE,
        CAMERA_START,
        CAMERA_STOP,
        CAMERA_RESTART,
    }
)

#: The operational subset an operator holds (control, but no create/update/delete).
_OPERATOR_CAMERA_PERMISSIONS: frozenset[Permission] = frozenset(
    {CAMERA_READ, CAMERA_START, CAMERA_STOP, CAMERA_RESTART}
)


def register_camera_permissions(registry: PermissionRegistry) -> PermissionRegistry:
    """
    Grant the camera permissions to the built-in roles on ``registry``.

    Returns the same registry so calls can be chained. Idempotent: granting an
    already-present permission is a no-op.
    """
    registry.grant(Role.SUPER_ADMIN, *ALL_CAMERA_PERMISSIONS)
    registry.grant(Role.ORG_ADMIN, *ALL_CAMERA_PERMISSIONS)
    registry.grant(Role.MANAGER, *ALL_CAMERA_PERMISSIONS)
    registry.grant(Role.OPERATOR, *_OPERATOR_CAMERA_PERMISSIONS)
    registry.grant(Role.VIEWER, CAMERA_READ)
    return registry


def default_camera_registry() -> PermissionRegistry:
    """Return a fresh :class:`PermissionRegistry` with camera grants applied."""
    return register_camera_permissions(PermissionRegistry())


__all__ = [
    "CAMERA_CREATE",
    "CAMERA_READ",
    "CAMERA_UPDATE",
    "CAMERA_DELETE",
    "CAMERA_START",
    "CAMERA_STOP",
    "CAMERA_RESTART",
    "ALL_CAMERA_PERMISSIONS",
    "register_camera_permissions",
    "default_camera_registry",
]
