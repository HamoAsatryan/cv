"""Unit tests for the camera RBAC vocabulary and role grants."""

from __future__ import annotations

from identity.domain.enums import Role
from identity.domain.permissions import PermissionRegistry
from identity.services.authorization import AuthorizationService

from cameras.permissions import (
    CAMERA_CREATE,
    CAMERA_DELETE,
    CAMERA_READ,
    CAMERA_START,
    default_camera_registry,
    register_camera_permissions,
)


def test_manager_and_admin_have_full_control() -> None:
    authz = AuthorizationService(default_camera_registry())
    for role in (Role.SUPER_ADMIN, Role.ORG_ADMIN, Role.MANAGER):
        for perm in (CAMERA_CREATE, CAMERA_DELETE, CAMERA_START, CAMERA_READ):
            assert authz.has_permission(perm, roles=[role]), (role, perm)


def test_operator_controls_but_cannot_create_or_delete() -> None:
    authz = AuthorizationService(default_camera_registry())
    assert authz.has_permission(CAMERA_START, roles=[Role.OPERATOR])
    assert authz.has_permission(CAMERA_READ, roles=[Role.OPERATOR])
    assert not authz.has_permission(CAMERA_CREATE, roles=[Role.OPERATOR])
    assert not authz.has_permission(CAMERA_DELETE, roles=[Role.OPERATOR])


def test_viewer_read_only() -> None:
    authz = AuthorizationService(default_camera_registry())
    assert authz.has_permission(CAMERA_READ, roles=[Role.VIEWER])
    assert not authz.has_permission(CAMERA_START, roles=[Role.VIEWER])


def test_registration_is_additive_to_existing_grants() -> None:
    registry = PermissionRegistry()
    # Project grants must survive camera registration (Open/Closed).
    assert registry.role_has(Role.VIEWER, "project:read")
    register_camera_permissions(registry)
    assert registry.role_has(Role.VIEWER, "project:read")
    assert registry.role_has(Role.VIEWER, CAMERA_READ)


def test_super_admin_bypasses_scope() -> None:
    authz = AuthorizationService(default_camera_registry())
    assert authz.has_permission(CAMERA_DELETE, roles=[], is_super_admin=True)
