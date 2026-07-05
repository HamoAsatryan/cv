"""
projects/service.py
-------------------
The :class:`ProjectService` — the project and project-membership use cases.

Creating a project seeds the creator as a project member with the ``MANAGER``
role so they can administer it. Slugs are unique within the owning organization.
Projects support activation/deactivation via the ``is_active`` flag.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from identity.domain.enums import Role
from identity.ports.clock import Clock

from projects.domain import Project, ProjectMember, slugify
from projects.errors import (
    DuplicateProjectMembershipError,
    ProjectAlreadyExistsError,
    ProjectMemberNotFoundError,
    ProjectNotFoundError,
)
from projects.ports import ProjectMemberRepository, ProjectRepository


class ProjectService:
    """Project lifecycle, activation, and membership management."""

    def __init__(
        self,
        *,
        projects: ProjectRepository,
        members: ProjectMemberRepository,
        clock: Clock,
    ) -> None:
        self._projects = projects
        self._members = members
        self._clock = clock

    # ── Project lifecycle ─────────────────────────────────────────────────
    def create(
        self,
        *,
        organization_id: UUID,
        name: str,
        creator_id: UUID,
        slug: str | None = None,
        is_active: bool = True,
    ) -> Project:
        """
        Create a project in an organization and seed the creator as manager.

        Raises:
            ProjectAlreadyExistsError: The slug is taken within the organization.
        """
        resolved_slug = slugify(slug if slug is not None else name)
        if self._projects.exists_by_slug(organization_id, resolved_slug):
            raise ProjectAlreadyExistsError(
                f"project slug {resolved_slug!r} is already taken in this "
                "organization"
            )
        now = self._clock.now()
        project = Project(
            project_id=uuid4(),
            organization_id=organization_id,
            name=name.strip(),
            slug=resolved_slug,
            is_active=is_active,
            settings={},
            created_at=now,
            updated_at=now,
        )
        self._projects.add(project)
        self._members.add(
            ProjectMember(
                membership_id=uuid4(),
                project_id=project.project_id,
                user_id=creator_id,
                role=Role.MANAGER,
                created_at=now,
            )
        )
        return project

    def get(self, project_id: UUID) -> Project:
        """
        Return the project with ``project_id``.

        Raises:
            ProjectNotFoundError: No such project.
        """
        project = self._projects.get(project_id)
        if project is None:
            raise ProjectNotFoundError(f"no project with id {project_id}")
        return project

    def list_for_organization(self, organization_id: UUID) -> list[Project]:
        """Return every project in an organization."""
        return self._projects.list_for_organization(organization_id)

    def list_for_user(self, user_id: UUID) -> list[Project]:
        """Return the projects ``user_id`` is a member of."""
        return self._projects.list_for_user(user_id)

    def rename(self, project_id: UUID, *, name: str) -> Project:
        """Rename a project."""
        project = self.get(project_id)
        updated = project.rename(name, now=self._clock.now())
        self._projects.update(updated)
        return updated

    def update_settings(
        self, project_id: UUID, *, settings: dict[str, object]
    ) -> Project:
        """Replace a project's settings document."""
        project = self.get(project_id)
        updated = project.with_settings(dict(settings), now=self._clock.now())
        self._projects.update(updated)
        return updated

    def activate(self, project_id: UUID) -> Project:
        """Activate a project."""
        project = self.get(project_id)
        updated = project.activated(now=self._clock.now())
        self._projects.update(updated)
        return updated

    def deactivate(self, project_id: UUID) -> Project:
        """Deactivate a project."""
        project = self.get(project_id)
        updated = project.deactivated(now=self._clock.now())
        self._projects.update(updated)
        return updated

    def set_active(self, project_id: UUID, *, is_active: bool) -> Project:
        """Set the activation flag explicitly."""
        return self.activate(project_id) if is_active else self.deactivate(project_id)

    # ── Membership ────────────────────────────────────────────────────────
    def add_member(
        self, project_id: UUID, *, user_id: UUID, role: Role
    ) -> ProjectMember:
        """
        Add ``user_id`` to the project with ``role``.

        Raises:
            ProjectNotFoundError: No such project.
            DuplicateProjectMembershipError: The user is already a member.
        """
        self.get(project_id)  # existence check
        if self._members.get(project_id, user_id) is not None:
            raise DuplicateProjectMembershipError(
                "user is already a member of this project"
            )
        member = ProjectMember(
            membership_id=uuid4(),
            project_id=project_id,
            user_id=user_id,
            role=role,
            created_at=self._clock.now(),
        )
        self._members.add(member)
        return member

    def change_member_role(
        self, project_id: UUID, *, user_id: UUID, role: Role
    ) -> ProjectMember:
        """
        Change a member's role.

        Raises:
            ProjectMemberNotFoundError: The user is not a member.
        """
        member = self._members.get(project_id, user_id)
        if member is None:
            raise ProjectMemberNotFoundError(
                "user is not a member of this project"
            )
        updated = member.with_role(role)
        self._members.update(updated)
        return updated

    def remove_member(self, project_id: UUID, *, user_id: UUID) -> None:
        """Remove a member (idempotent)."""
        self._members.remove(project_id, user_id)

    def list_members(self, project_id: UUID) -> list[ProjectMember]:
        """Return every membership of the project."""
        self.get(project_id)  # existence check
        return self._members.list_for_project(project_id)

    def role_of(self, project_id: UUID, user_id: UUID) -> Role | None:
        """Return the role ``user_id`` holds in the project, or ``None``."""
        return self._members.get_role(project_id, user_id)


__all__ = ["ProjectService"]
