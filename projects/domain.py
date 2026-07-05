"""
projects/domain.py
------------------
The Projects context's framework-free domain: the :class:`Project` aggregate and
its :class:`ProjectMember` records.

A project belongs to exactly one organization, has a settings document, an
``is_active`` activation flag, and members each holding a
:class:`~identity.domain.enums.Role` *within that project*. Project slugs are
unique within their organization (the same slug may exist in two different
organizations).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any
from uuid import UUID

from identity.domain.enums import Role

from organizations.domain import slugify

__all__ = ["Project", "ProjectMember", "slugify"]


@dataclass(frozen=True, slots=True)
class Project:
    """
    The project aggregate.

    Attributes:
        project_id: Stable unique identity (UUID).
        organization_id: The owning organization's id.
        name: Human-readable display name.
        slug: URL-safe identifier, unique within the organization.
        is_active: Whether the project is activated (usable).
        settings: A free-form, JSON-serialisable settings document.
        created_at: UTC creation timestamp.
        updated_at: UTC timestamp of the last mutation.
    """

    project_id: UUID
    organization_id: UUID
    name: str
    slug: str
    is_active: bool = True
    settings: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.min)
    updated_at: datetime = field(default_factory=lambda: datetime.min)

    def rename(self, name: str, *, now: datetime) -> "Project":
        """Return a copy with a new display ``name``."""
        return replace(self, name=name.strip(), updated_at=now)

    def with_settings(
        self, settings: dict[str, Any], *, now: datetime
    ) -> "Project":
        """Return a copy whose settings are replaced by ``settings``."""
        return replace(self, settings=dict(settings), updated_at=now)

    def activated(self, *, now: datetime) -> "Project":
        """Return a copy marked active."""
        return replace(self, is_active=True, updated_at=now)

    def deactivated(self, *, now: datetime) -> "Project":
        """Return a copy marked inactive."""
        return replace(self, is_active=False, updated_at=now)


@dataclass(frozen=True, slots=True)
class ProjectMember:
    """
    A user's membership in a project, carrying their scoped role.

    Attributes:
        membership_id: The membership record identity (UUID).
        project_id: The project the membership belongs to.
        user_id: The member user's id.
        role: The role the user holds within this project.
        created_at: UTC timestamp the membership was created.
    """

    membership_id: UUID
    project_id: UUID
    user_id: UUID
    role: Role
    created_at: datetime

    def with_role(self, role: Role) -> "ProjectMember":
        """Return a copy with a changed ``role``."""
        return replace(self, role=role)
