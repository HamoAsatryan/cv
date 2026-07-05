"""
identity/domain/enums.py
------------------------
Core identity enumerations: the built-in RBAC roles and the account lifecycle
status.

These are pure domain value types — no persistence, no framework, no I/O — so
they can be shared freely across the domain, the services, and every adapter
(SQLAlchemy, JWT, the REST layer) without creating a dependency on any of them.
"""

from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    """
    A built-in RBAC role.

    Roles are ordered from most to least privileged. ``SUPER_ADMIN`` is a
    *global* platform role (carried on the user record itself); the remaining
    four are *scoped* roles, assigned to a user within an organization or a
    project. The permission set each role grants is defined by the
    :class:`~identity.domain.permissions.PermissionRegistry`, which is
    extensible without changing this enum.
    """

    SUPER_ADMIN = "super_admin"
    ORG_ADMIN = "org_admin"
    MANAGER = "manager"
    OPERATOR = "operator"
    VIEWER = "viewer"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class AccountStatus(str, Enum):
    """
    The lifecycle status of a user account.

    * ``ACTIVE`` — the account may authenticate and use the platform.
    * ``DISABLED`` — the account is retained but may not authenticate
      (administrative suspension or self-service deactivation).
    * ``PENDING`` — the account exists but has not yet been activated (reserved
      for a future email-verification flow; treated as non-authenticating).
    """

    ACTIVE = "active"
    DISABLED = "disabled"
    PENDING = "pending"

    @property
    def can_authenticate(self) -> bool:
        """Whether an account in this status is permitted to authenticate."""
        return self is AccountStatus.ACTIVE

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


__all__ = ["Role", "AccountStatus"]
