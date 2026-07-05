"""
organizations/domain.py
-----------------------
The Organizations context's framework-free domain: the
:class:`Organization` aggregate, its :class:`OrganizationMember` records, and a
:func:`slugify` helper for deriving URL-safe organization slugs.

An organization has exactly one owner (a user), a mutable free-form settings
document, and a set of members each holding one :class:`~identity.domain.enums.Role`
*within that organization* — the scope the authorization service consults.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any
from uuid import UUID

from identity.domain.enums import Role

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    """
    Derive a lower-case, hyphen-separated slug from ``value``.

    Non-alphanumeric runs collapse to a single hyphen; leading/trailing hyphens
    are trimmed. An empty result (e.g. all punctuation) raises ``ValueError``
    so a caller never persists a blank slug.
    """
    slug = _SLUG_STRIP.sub("-", value.strip().lower()).strip("-")
    if not slug:
        raise ValueError("cannot derive a slug from the supplied name")
    return slug


@dataclass(frozen=True, slots=True)
class Organization:
    """
    The organization aggregate (a tenant).

    Attributes:
        organization_id: Stable unique identity (UUID).
        name: Human-readable display name.
        slug: URL-safe unique identifier.
        owner_id: The owning user's id.
        settings: A free-form, JSON-serialisable settings document.
        created_at: UTC creation timestamp.
        updated_at: UTC timestamp of the last mutation.
    """

    organization_id: UUID
    name: str
    slug: str
    owner_id: UUID
    settings: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.min)
    updated_at: datetime = field(default_factory=lambda: datetime.min)

    def rename(self, name: str, *, now: datetime) -> "Organization":
        """Return a copy with a new display ``name``."""
        return replace(self, name=name.strip(), updated_at=now)

    def with_settings(
        self, settings: dict[str, Any], *, now: datetime
    ) -> "Organization":
        """Return a copy whose settings are replaced by ``settings``."""
        return replace(self, settings=dict(settings), updated_at=now)

    def with_owner(self, owner_id: UUID, *, now: datetime) -> "Organization":
        """Return a copy transferring ownership to ``owner_id``."""
        return replace(self, owner_id=owner_id, updated_at=now)


@dataclass(frozen=True, slots=True)
class OrganizationMember:
    """
    A user's membership in an organization, carrying their scoped role.

    Attributes:
        membership_id: The membership record identity (UUID).
        organization_id: The organization the membership belongs to.
        user_id: The member user's id.
        role: The role the user holds within this organization.
        created_at: UTC timestamp the membership was created.
    """

    membership_id: UUID
    organization_id: UUID
    user_id: UUID
    role: Role
    created_at: datetime

    def with_role(self, role: Role) -> "OrganizationMember":
        """Return a copy with a changed ``role``."""
        return replace(self, role=role)


__all__ = ["Organization", "OrganizationMember", "slugify"]
