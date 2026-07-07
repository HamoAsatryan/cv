"""
notifications/api/permissions.py
--------------------------------
The Notification context's RBAC vocabulary and its role grants.

Following the Open/Closed design of :mod:`identity.domain.permissions` (and
mirroring :mod:`cameras.permissions` / :mod:`processing.permissions`), a
notification permission is an opaque ``"notification:action"`` string, and the
role -> permission grants are *registered into an injected*
:class:`~identity.domain.permissions.PermissionRegistry` rather than baked into
the identity layer. The Notification API thus adds its own capabilities without
modifying any frozen identity code.

Notifications are a **platform-wide** resource (they are not owned by a single
project or organization), so authorization is resolved against the roles a
caller holds across their organization memberships (see
:mod:`notifications.api.dependencies`). The grants below decide which of those
roles may read, retry, or send notifications.

Grants (least-privilege):

* ``SUPER_ADMIN`` / ``ORG_ADMIN`` / ``MANAGER`` — full notification control.
* ``OPERATOR`` — read plus operational control (retry failed deliveries, send a
  test notification).
* ``VIEWER`` — read only.
"""

from __future__ import annotations

from identity.domain.enums import Role
from identity.domain.permissions import Permission, PermissionRegistry

# ── Notification permission vocabulary ──────────────────────────────────────
NOTIFICATION_READ: Permission = "notification:read"
NOTIFICATION_RETRY: Permission = "notification:retry"
NOTIFICATION_SEND: Permission = "notification:send"

#: Every notification permission (for the admin/manager grants and validation).
ALL_NOTIFICATION_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        NOTIFICATION_READ,
        NOTIFICATION_RETRY,
        NOTIFICATION_SEND,
    }
)

#: The operational subset an operator holds (read + retry + send test).
_OPERATOR_NOTIFICATION_PERMISSIONS: frozenset[Permission] = frozenset(
    {NOTIFICATION_READ, NOTIFICATION_RETRY, NOTIFICATION_SEND}
)


def register_notification_permissions(
    registry: PermissionRegistry,
) -> PermissionRegistry:
    """
    Grant the notification permissions to the built-in roles on ``registry``.

    Returns the same registry so calls can be chained. Idempotent: granting an
    already-present permission is a no-op.
    """
    registry.grant(Role.SUPER_ADMIN, *ALL_NOTIFICATION_PERMISSIONS)
    registry.grant(Role.ORG_ADMIN, *ALL_NOTIFICATION_PERMISSIONS)
    registry.grant(Role.MANAGER, *ALL_NOTIFICATION_PERMISSIONS)
    registry.grant(Role.OPERATOR, *_OPERATOR_NOTIFICATION_PERMISSIONS)
    registry.grant(Role.VIEWER, NOTIFICATION_READ)
    return registry


def default_notification_registry() -> PermissionRegistry:
    """Return a fresh :class:`PermissionRegistry` with notification grants applied."""
    return register_notification_permissions(PermissionRegistry())


__all__ = [
    "NOTIFICATION_READ",
    "NOTIFICATION_RETRY",
    "NOTIFICATION_SEND",
    "ALL_NOTIFICATION_PERMISSIONS",
    "register_notification_permissions",
    "default_notification_registry",
]
