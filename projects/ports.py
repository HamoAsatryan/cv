"""
projects/ports.py
-----------------
The persistence ports for the Projects context.

The service depends only on these abstractions; the SQLAlchemy adapters
implement them. Slug lookups are scoped to an organization, and membership
queries (``get_role``, ``list_for_user``) back the authorization layer's
project-scoped role resolution.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from identity.domain.enums import Role

from projects.domain import Project, ProjectMember


class ProjectRepository(ABC):
    """Persists and retrieves the :class:`~projects.domain.Project` aggregate."""

    @abstractmethod
    def add(self, project: Project) -> None:
        """Persist a new project."""
        raise NotImplementedError

    @abstractmethod
    def get(self, project_id: UUID) -> Project | None:
        """Return the project with ``project_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def get_by_slug(self, organization_id: UUID, slug: str) -> Project | None:
        """Return the project with ``slug`` in ``organization_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def exists_by_slug(self, organization_id: UUID, slug: str) -> bool:
        """Return whether ``slug`` is taken within ``organization_id``."""
        raise NotImplementedError

    @abstractmethod
    def update(self, project: Project) -> None:
        """Persist mutations to an existing project."""
        raise NotImplementedError

    @abstractmethod
    def list_for_organization(self, organization_id: UUID) -> list[Project]:
        """Return every project belonging to ``organization_id``."""
        raise NotImplementedError

    @abstractmethod
    def list_for_user(self, user_id: UUID) -> list[Project]:
        """Return the projects ``user_id`` is a member of."""
        raise NotImplementedError


class ProjectMemberRepository(ABC):
    """Persists and retrieves :class:`~projects.domain.ProjectMember` records."""

    @abstractmethod
    def add(self, member: ProjectMember) -> None:
        """Persist a new membership."""
        raise NotImplementedError

    @abstractmethod
    def get(self, project_id: UUID, user_id: UUID) -> ProjectMember | None:
        """Return the membership of ``user_id`` in ``project_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def get_role(self, project_id: UUID, user_id: UUID) -> Role | None:
        """Return the role ``user_id`` holds in ``project_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def list_for_project(self, project_id: UUID) -> list[ProjectMember]:
        """Return every membership of ``project_id``."""
        raise NotImplementedError

    @abstractmethod
    def update(self, member: ProjectMember) -> None:
        """Persist a membership mutation (e.g. a role change)."""
        raise NotImplementedError

    @abstractmethod
    def remove(self, project_id: UUID, user_id: UUID) -> None:
        """Delete the membership of ``user_id`` in ``project_id`` (idempotent)."""
        raise NotImplementedError


__all__ = ["ProjectRepository", "ProjectMemberRepository"]
