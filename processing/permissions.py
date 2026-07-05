"""
processing/permissions.py
-------------------------
The Processing context's RBAC vocabulary and its role grants.

Following the Open/Closed design of :mod:`identity.domain.permissions` (and
mirroring :mod:`cameras.permissions`), a processing permission is an opaque
``"processing:action"`` string, and the role → permission grants are *registered
into an injected* :class:`~identity.domain.permissions.PermissionRegistry` rather
than baked into the identity layer. The Processing module thus adds its own
capabilities without modifying any frozen identity code.

Grants (least-privilege):

* ``SUPER_ADMIN`` / ``ORG_ADMIN`` / ``MANAGER`` — full processing control.
* ``OPERATOR`` — read plus operational control (start/stop/restart), but may not
  create processing jobs.
* ``VIEWER`` — read only.
"""

from __future__ import annotations

from identity.domain.enums import Role
from identity.domain.permissions import Permission, PermissionRegistry

# ── Processing permission vocabulary ────────────────────────────────────────
PROCESSING_CREATE: Permission = "processing:create"
PROCESSING_READ: Permission = "processing:read"
PROCESSING_START: Permission = "processing:start"
PROCESSING_STOP: Permission = "processing:stop"
PROCESSING_RESTART: Permission = "processing:restart"

#: Every processing permission (used for the admin/manager grants and validation).
ALL_PROCESSING_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        PROCESSING_CREATE,
        PROCESSING_READ,
        PROCESSING_START,
        PROCESSING_STOP,
        PROCESSING_RESTART,
    }
)

#: The operational subset an operator holds (control, but no create).
_OPERATOR_PROCESSING_PERMISSIONS: frozenset[Permission] = frozenset(
    {PROCESSING_READ, PROCESSING_START, PROCESSING_STOP, PROCESSING_RESTART}
)


def register_processing_permissions(
    registry: PermissionRegistry,
) -> PermissionRegistry:
    """
    Grant the processing permissions to the built-in roles on ``registry``.

    Returns the same registry so calls can be chained. Idempotent: granting an
    already-present permission is a no-op.
    """
    registry.grant(Role.SUPER_ADMIN, *ALL_PROCESSING_PERMISSIONS)
    registry.grant(Role.ORG_ADMIN, *ALL_PROCESSING_PERMISSIONS)
    registry.grant(Role.MANAGER, *ALL_PROCESSING_PERMISSIONS)
    registry.grant(Role.OPERATOR, *_OPERATOR_PROCESSING_PERMISSIONS)
    registry.grant(Role.VIEWER, PROCESSING_READ)
    return registry


def default_processing_registry() -> PermissionRegistry:
    """
    Return a fresh registry with **both** camera and processing grants applied.

    A processing job is attached to a camera and authorized within the camera's
    project, so a self-contained processing deployment needs the camera grants
    too. Building on :func:`~cameras.permissions.default_camera_registry` keeps
    that composition explicit without modifying either module.
    """
    from cameras.permissions import default_camera_registry

    return register_processing_permissions(default_camera_registry())


__all__ = [
    "PROCESSING_CREATE",
    "PROCESSING_READ",
    "PROCESSING_START",
    "PROCESSING_STOP",
    "PROCESSING_RESTART",
    "ALL_PROCESSING_PERMISSIONS",
    "register_processing_permissions",
    "default_processing_registry",
]
