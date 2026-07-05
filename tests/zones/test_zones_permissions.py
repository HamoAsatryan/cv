"""Unit tests for the zone RBAC vocabulary and role grants."""

from __future__ import annotations

from identity.domain.enums import Role
from identity.domain.permissions import PermissionRegistry
from identity.services.authorization import AuthorizationService

from zones.permissions import (
    ZONE_CREATE,
    ZONE_DELETE,
    ZONE_READ,
    ZONE_UPDATE,
    default_zone_registry,
    register_zone_permissions,
)


def test_manager_and_admin_have_full_control() -> None:
    authz = AuthorizationService(default_zone_registry())
    for role in (Role.SUPER_ADMIN, Role.ORG_ADMIN, Role.MANAGER):
        for perm in (ZONE_CREATE, ZONE_READ, ZONE_UPDATE, ZONE_DELETE):
            assert authz.has_permission(perm, roles=[role]), (role, perm)


def test_operator_is_read_only() -> None:
    authz = AuthorizationService(default_zone_registry())
    assert authz.has_permission(ZONE_READ, roles=[Role.OPERATOR])
    assert not authz.has_permission(ZONE_CREATE, roles=[Role.OPERATOR])
    assert not authz.has_permission(ZONE_UPDATE, roles=[Role.OPERATOR])
    assert not authz.has_permission(ZONE_DELETE, roles=[Role.OPERATOR])


def test_viewer_read_only() -> None:
    authz = AuthorizationService(default_zone_registry())
    assert authz.has_permission(ZONE_READ, roles=[Role.VIEWER])
    assert not authz.has_permission(ZONE_UPDATE, roles=[Role.VIEWER])


def test_registration_is_additive_to_existing_grants() -> None:
    registry = PermissionRegistry()
    # Project grants must survive zone registration (Open/Closed).
    assert registry.role_has(Role.VIEWER, "project:read")
    register_zone_permissions(registry)
    assert registry.role_has(Role.VIEWER, "project:read")
    assert registry.role_has(Role.VIEWER, ZONE_READ)


def test_default_registry_also_carries_camera_permissions() -> None:
    # Zones authorize through the owning camera's project scope, so the default
    # registry layers zone grants on top of the camera grants.
    registry = default_zone_registry()
    assert registry.role_has(Role.VIEWER, "camera:read")
    assert registry.role_has(Role.MANAGER, ZONE_CREATE)


def test_super_admin_bypasses_scope() -> None:
    authz = AuthorizationService(default_zone_registry())
    assert authz.has_permission(ZONE_DELETE, roles=[], is_super_admin=True)
