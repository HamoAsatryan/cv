"""
identity/domain/permissions.py
------------------------------
The RBAC permission model: the permission vocabulary, the built-in
role → permission grants, and an **extensible** :class:`PermissionRegistry`.

Design goals (Open/Closed, SOLID):

* A **permission** is an opaque ``"resource:action"`` string (e.g.
  ``"project:create"``). Using strings — rather than a closed ``Enum`` — is what
  makes the vocabulary extensible: a new capability is a new constant, and a
  downstream package (or a future plan/feature module) can mint its own
  permissions without editing this file.
* A :class:`PermissionRegistry` maps each :class:`~identity.domain.enums.Role`
  to the set of permissions it grants. It ships with sensible built-in grants
  but is fully mutable at composition time (``grant`` / ``register_role``), so
  new roles and permissions can be added without modifying existing code.
* The registry holds **no global state** — a fresh instance is created and
  injected, so tests and multiple deployments never share mutable role tables.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from identity.domain.enums import Role

#: A permission is an opaque ``"resource:action"`` capability string.
Permission = str


# ── Built-in permission vocabulary ──────────────────────────────────────────
# Users
USER_READ: Permission = "user:read"
USER_MANAGE: Permission = "user:manage"

# Organizations
ORG_CREATE: Permission = "organization:create"
ORG_READ: Permission = "organization:read"
ORG_UPDATE: Permission = "organization:update"
ORG_DELETE: Permission = "organization:delete"
ORG_MANAGE_MEMBERS: Permission = "organization:manage_members"

# Projects
PROJECT_CREATE: Permission = "project:create"
PROJECT_READ: Permission = "project:read"
PROJECT_UPDATE: Permission = "project:update"
PROJECT_DELETE: Permission = "project:delete"
PROJECT_MANAGE_MEMBERS: Permission = "project:manage_members"
PROJECT_ACTIVATE: Permission = "project:activate"

#: Every built-in permission, for the super-admin grant and validation.
ALL_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        USER_READ,
        USER_MANAGE,
        ORG_CREATE,
        ORG_READ,
        ORG_UPDATE,
        ORG_DELETE,
        ORG_MANAGE_MEMBERS,
        PROJECT_CREATE,
        PROJECT_READ,
        PROJECT_UPDATE,
        PROJECT_DELETE,
        PROJECT_MANAGE_MEMBERS,
        PROJECT_ACTIVATE,
    }
)


#: The default grants for each built-in role. ``SUPER_ADMIN`` receives every
#: permission; the scoped roles receive a decreasing subset.
_DEFAULT_GRANTS: dict[Role, frozenset[Permission]] = {
    Role.SUPER_ADMIN: ALL_PERMISSIONS,
    Role.ORG_ADMIN: frozenset(
        {
            USER_READ,
            ORG_READ,
            ORG_UPDATE,
            ORG_MANAGE_MEMBERS,
            PROJECT_CREATE,
            PROJECT_READ,
            PROJECT_UPDATE,
            PROJECT_DELETE,
            PROJECT_MANAGE_MEMBERS,
            PROJECT_ACTIVATE,
        }
    ),
    Role.MANAGER: frozenset(
        {
            USER_READ,
            ORG_READ,
            PROJECT_CREATE,
            PROJECT_READ,
            PROJECT_UPDATE,
            PROJECT_MANAGE_MEMBERS,
            PROJECT_ACTIVATE,
        }
    ),
    Role.OPERATOR: frozenset(
        {
            USER_READ,
            ORG_READ,
            PROJECT_READ,
            PROJECT_UPDATE,
        }
    ),
    Role.VIEWER: frozenset(
        {
            USER_READ,
            ORG_READ,
            PROJECT_READ,
        }
    ),
}


class PermissionRegistry:
    """
    A mutable, per-instance mapping of roles to the permissions they grant.

    The registry is the single source of truth for "what can this role do?". It
    starts from the built-in grants and can be extended at composition time:

    * :meth:`grant` adds one or more permissions to an existing role;
    * :meth:`register_role` introduces a brand-new role with its own grant set;
    * :meth:`permissions_for` / :meth:`role_has` answer authorization queries.

    Because each instance owns its own table (no module-level singleton), tests
    and independent deployments never interfere with one another.
    """

    def __init__(
        self,
        grants: Mapping[Role, Iterable[Permission]] | None = None,
    ) -> None:
        source = grants if grants is not None else _DEFAULT_GRANTS
        self._grants: dict[Role, set[Permission]] = {
            role: set(perms) for role, perms in source.items()
        }

    def grant(self, role: Role, *permissions: Permission) -> "PermissionRegistry":
        """
        Grant one or more ``permissions`` to ``role`` (creating it if unknown).

        Returns ``self`` so grants can be chained. This is the Open/Closed
        extension seam: new capabilities are added here, never by editing the
        built-in table.
        """
        self._grants.setdefault(role, set()).update(permissions)
        return self

    def register_role(
        self, role: Role, permissions: Iterable[Permission]
    ) -> "PermissionRegistry":
        """Register (or replace) ``role`` with exactly ``permissions``."""
        self._grants[role] = set(permissions)
        return self

    def permissions_for(self, roles: Iterable[Role]) -> frozenset[Permission]:
        """Return the union of permissions granted by all of ``roles``."""
        result: set[Permission] = set()
        for role in roles:
            result |= self._grants.get(role, set())
        return frozenset(result)

    def role_has(self, role: Role, permission: Permission) -> bool:
        """Whether ``role`` (alone) grants ``permission``."""
        return permission in self._grants.get(role, set())

    def known_roles(self) -> frozenset[Role]:
        """Return every role the registry currently knows about."""
        return frozenset(self._grants)


__all__ = [
    "Permission",
    "USER_READ",
    "USER_MANAGE",
    "ORG_CREATE",
    "ORG_READ",
    "ORG_UPDATE",
    "ORG_DELETE",
    "ORG_MANAGE_MEMBERS",
    "PROJECT_CREATE",
    "PROJECT_READ",
    "PROJECT_UPDATE",
    "PROJECT_DELETE",
    "PROJECT_MANAGE_MEMBERS",
    "PROJECT_ACTIVATE",
    "ALL_PERMISSIONS",
    "PermissionRegistry",
]
