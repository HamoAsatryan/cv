"""
video_analysis/permissions.py
------------------------------
The Video Analysis context's RBAC vocabulary and its role grants.

Following the Open/Closed design of :mod:`identity.domain.permissions` (and
mirroring :mod:`cameras.permissions` / :mod:`processing.permissions`), a video
permission is an opaque ``"video:action"`` string, and the role → permission
grants are *registered into an injected*
:class:`~identity.domain.permissions.PermissionRegistry` rather than baked into
the identity layer. The context thus adds its own capabilities without modifying
any frozen identity code.

Grants (least-privilege):

* ``SUPER_ADMIN`` / ``ORG_ADMIN`` / ``MANAGER`` — full video-analysis control.
* ``OPERATOR`` — upload, read, and operational control (start/cancel/restart),
  but may not delete an upload.
* ``VIEWER`` — read only.
"""

from __future__ import annotations

from identity.domain.enums import Role
from identity.domain.permissions import Permission, PermissionRegistry

# ── Video Analysis permission vocabulary ────────────────────────────────────
VIDEO_UPLOAD: Permission = "video:upload"
VIDEO_READ: Permission = "video:read"
VIDEO_DELETE: Permission = "video:delete"
VIDEO_START: Permission = "video:start"
VIDEO_CANCEL: Permission = "video:cancel"
VIDEO_RESTART: Permission = "video:restart"

#: Every video permission (used for the admin/manager grants and validation).
ALL_VIDEO_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        VIDEO_UPLOAD,
        VIDEO_READ,
        VIDEO_DELETE,
        VIDEO_START,
        VIDEO_CANCEL,
        VIDEO_RESTART,
    }
)

#: The operational subset an operator holds (upload + control, but no delete).
_OPERATOR_VIDEO_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        VIDEO_UPLOAD,
        VIDEO_READ,
        VIDEO_START,
        VIDEO_CANCEL,
        VIDEO_RESTART,
    }
)


def register_video_permissions(
    registry: PermissionRegistry,
) -> PermissionRegistry:
    """
    Grant the video-analysis permissions to the built-in roles on ``registry``.

    Returns the same registry so calls can be chained. Idempotent: granting an
    already-present permission is a no-op.
    """
    registry.grant(Role.SUPER_ADMIN, *ALL_VIDEO_PERMISSIONS)
    registry.grant(Role.ORG_ADMIN, *ALL_VIDEO_PERMISSIONS)
    registry.grant(Role.MANAGER, *ALL_VIDEO_PERMISSIONS)
    registry.grant(Role.OPERATOR, *_OPERATOR_VIDEO_PERMISSIONS)
    registry.grant(Role.VIEWER, VIDEO_READ)
    return registry


def default_video_registry() -> PermissionRegistry:
    """
    Return a fresh registry with camera, processing, **and** video grants.

    A video analysis run drives the processing engine against a (temporary)
    camera and is authorized within a project, so a self-contained deployment
    needs the camera and processing grants too. Building on
    :func:`~processing.permissions.default_processing_registry` keeps that
    composition explicit without modifying either module.
    """
    from processing.permissions import default_processing_registry

    return register_video_permissions(default_processing_registry())


__all__ = [
    "VIDEO_UPLOAD",
    "VIDEO_READ",
    "VIDEO_DELETE",
    "VIDEO_START",
    "VIDEO_CANCEL",
    "VIDEO_RESTART",
    "ALL_VIDEO_PERMISSIONS",
    "register_video_permissions",
    "default_video_registry",
]
