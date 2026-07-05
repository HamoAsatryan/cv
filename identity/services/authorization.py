"""
identity/services/authorization.py
----------------------------------
The :class:`AuthorizationService` — the use case that answers *"are you
allowed?"*.

It is intentionally *scope-agnostic*: it never resolves who is a member of which
organization or project (that is the organizations/projects contexts' job). It
only decides, given a set of roles a principal holds **in some scope** and
whether that principal is the global super admin, whether a required permission
is granted. This keeps the authorization core small, reusable across every
scope, and free of any dependency on the tenant packages.

The role → permission mapping comes from an injected
:class:`~identity.domain.permissions.PermissionRegistry`, so grants are
configuration, not code — new roles/permissions extend the registry without
touching this service (Open/Closed).
"""

from __future__ import annotations

from collections.abc import Iterable

from identity.domain.enums import Role
from identity.domain.permissions import Permission, PermissionRegistry
from identity.errors import AuthorizationError


class AuthorizationService:
    """Decides whether a set of held roles grants a required permission."""

    def __init__(self, registry: PermissionRegistry) -> None:
        self._registry = registry

    @property
    def registry(self) -> PermissionRegistry:
        """The permission registry backing this service."""
        return self._registry

    def has_permission(
        self,
        permission: Permission,
        *,
        roles: Iterable[Role] = (),
        is_super_admin: bool = False,
    ) -> bool:
        """
        Return whether ``permission`` is granted.

        The global super admin is granted everything. Otherwise the permission
        must be present in the union of the grants of ``roles``.
        """
        if is_super_admin:
            return True
        return permission in self._registry.permissions_for(roles)

    def require(
        self,
        permission: Permission,
        *,
        roles: Iterable[Role] = (),
        is_super_admin: bool = False,
    ) -> None:
        """
        Assert that ``permission`` is granted, raising otherwise.

        Raises:
            AuthorizationError: The permission is not granted by the super-admin
                flag nor by any of ``roles``.
        """
        # Materialise once so the error message can list the held roles.
        held = tuple(roles)
        if not self.has_permission(
            permission, roles=held, is_super_admin=is_super_admin
        ):
            raise AuthorizationError(
                f"permission {permission!r} is required but not granted"
            )


__all__ = ["AuthorizationService"]
