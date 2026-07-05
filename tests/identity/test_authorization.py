"""Unit tests for the RBAC permission registry and authorization service."""

from __future__ import annotations

import pytest

from identity.domain.enums import Role
from identity.domain.permissions import (
    ORG_READ,
    PROJECT_CREATE,
    PROJECT_DELETE,
    USER_READ,
    PermissionRegistry,
)
from identity.errors import AuthorizationError
from identity.services.authorization import AuthorizationService


def test_built_in_role_grants() -> None:
    registry = PermissionRegistry()
    assert registry.role_has(Role.ORG_ADMIN, PROJECT_DELETE) is True
    assert registry.role_has(Role.VIEWER, PROJECT_DELETE) is False
    assert registry.role_has(Role.VIEWER, ORG_READ) is True


def test_super_admin_bypasses_scope() -> None:
    authz = AuthorizationService(PermissionRegistry())
    # No roles at all, but super admin → everything is allowed.
    assert authz.has_permission(PROJECT_DELETE, roles=[], is_super_admin=True)
    authz.require(PROJECT_DELETE, roles=[], is_super_admin=True)


def test_viewer_denied_write_permission() -> None:
    authz = AuthorizationService(PermissionRegistry())
    assert not authz.has_permission(PROJECT_CREATE, roles=[Role.VIEWER])
    with pytest.raises(AuthorizationError):
        authz.require(PROJECT_CREATE, roles=[Role.VIEWER])


def test_union_of_roles() -> None:
    authz = AuthorizationService(PermissionRegistry())
    # Manager can create projects; combined with viewer still can.
    assert authz.has_permission(
        PROJECT_CREATE, roles=[Role.VIEWER, Role.MANAGER]
    )


def test_permissions_are_extensible() -> None:
    registry = PermissionRegistry()
    custom = "camera:manage"
    registry.grant(Role.OPERATOR, custom)
    authz = AuthorizationService(registry)
    assert authz.has_permission(custom, roles=[Role.OPERATOR])
    # Existing role unaffected for the new permission.
    assert not authz.has_permission(custom, roles=[Role.VIEWER])


def test_register_new_role() -> None:
    registry = PermissionRegistry()
    # Reuse an existing enum member to model a re-scoped role set.
    registry.register_role(Role.OPERATOR, [USER_READ])
    assert registry.role_has(Role.OPERATOR, USER_READ)
    assert not registry.role_has(Role.OPERATOR, ORG_READ)
