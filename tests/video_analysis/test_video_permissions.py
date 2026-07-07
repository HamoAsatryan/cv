"""
tests/video_analysis/test_video_permissions.py
----------------------------------------------
Unit tests for the Video Analysis RBAC grants: the ``video:*`` vocabulary and the
least-privilege role → permission registration, built on top of the camera and
processing registries.
"""

from __future__ import annotations

from identity.domain.enums import Role

from cameras.permissions import ALL_CAMERA_PERMISSIONS
from processing.permissions import ALL_PROCESSING_PERMISSIONS
from video_analysis.permissions import (
    ALL_VIDEO_PERMISSIONS,
    VIDEO_DELETE,
    VIDEO_READ,
    VIDEO_START,
    VIDEO_UPLOAD,
    default_video_registry,
)


def test_admin_roles_hold_every_video_permission() -> None:
    registry = default_video_registry()
    for role in (Role.SUPER_ADMIN, Role.ORG_ADMIN, Role.MANAGER):
        for permission in ALL_VIDEO_PERMISSIONS:
            assert registry.role_has(role, permission)


def test_operator_has_control_but_not_delete() -> None:
    registry = default_video_registry()
    assert registry.role_has(Role.OPERATOR, VIDEO_UPLOAD)
    assert registry.role_has(Role.OPERATOR, VIDEO_START)
    assert not registry.role_has(Role.OPERATOR, VIDEO_DELETE)


def test_viewer_is_read_only() -> None:
    registry = default_video_registry()
    assert registry.role_has(Role.VIEWER, VIDEO_READ)
    assert not registry.role_has(Role.VIEWER, VIDEO_UPLOAD)


def test_registry_includes_camera_and_processing_grants() -> None:
    registry = default_video_registry()
    for permission in ALL_CAMERA_PERMISSIONS | ALL_PROCESSING_PERMISSIONS:
        assert registry.role_has(Role.MANAGER, permission)
