"""
organizations/errors.py
-----------------------
The Organizations context's domain-typed exception hierarchy.

Hierarchy::

    OrganizationError                       (base)
    ├── OrganizationNotFoundError           (no such organization)
    ├── OrganizationAlreadyExistsError      (slug already taken)
    ├── OrganizationMemberNotFoundError     (user is not a member)
    └── DuplicateMembershipError            (user is already a member)
"""

from __future__ import annotations


class OrganizationError(Exception):
    """Base class for every failure raised by the Organizations context."""


class OrganizationNotFoundError(OrganizationError):
    """No organization matched the supplied identifier."""


class OrganizationAlreadyExistsError(OrganizationError):
    """An organization with the supplied slug already exists."""


class OrganizationMemberNotFoundError(OrganizationError):
    """The user is not a member of the organization."""


class DuplicateMembershipError(OrganizationError):
    """The user is already a member of the organization."""


__all__ = [
    "OrganizationError",
    "OrganizationNotFoundError",
    "OrganizationAlreadyExistsError",
    "OrganizationMemberNotFoundError",
    "DuplicateMembershipError",
]
