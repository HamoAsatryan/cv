"""
projects/repository.py
----------------------
SQLAlchemy adapters implementing the Projects persistence ports, bound to a
request session and mapping ORM rows to the framework-free domain aggregates.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from identity.domain.enums import Role
from identity.infrastructure.mapping import ensure_utc

from projects.domain import Project, ProjectMember
from projects.orm import ProjectMemberORM, ProjectORM
from projects.ports import ProjectMemberRepository, ProjectRepository


def _to_project(row: ProjectORM) -> Project:
    return Project(
        project_id=UUID(row.id),
        organization_id=UUID(row.organization_id),
        name=row.name,
        slug=row.slug,
        is_active=row.is_active,
        settings=dict(row.settings),
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
    )


def _to_member(row: ProjectMemberORM) -> ProjectMember:
    return ProjectMember(
        membership_id=UUID(row.id),
        project_id=UUID(row.project_id),
        user_id=UUID(row.user_id),
        role=Role(row.role),
        created_at=ensure_utc(row.created_at),
    )


class SqlProjectRepository(ProjectRepository):
    """A SQLAlchemy-backed project repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, project: Project) -> None:
        self._session.add(
            ProjectORM(
                id=str(project.project_id),
                organization_id=str(project.organization_id),
                name=project.name,
                slug=project.slug,
                is_active=project.is_active,
                settings=dict(project.settings),
                created_at=project.created_at,
                updated_at=project.updated_at,
            )
        )
        self._session.flush()

    def get(self, project_id: UUID) -> Project | None:
        row = self._session.get(ProjectORM, str(project_id))
        return _to_project(row) if row is not None else None

    def get_by_slug(self, organization_id: UUID, slug: str) -> Project | None:
        stmt = select(ProjectORM).where(
            ProjectORM.organization_id == str(organization_id),
            ProjectORM.slug == slug,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_project(row) if row is not None else None

    def exists_by_slug(self, organization_id: UUID, slug: str) -> bool:
        stmt = select(ProjectORM.id).where(
            ProjectORM.organization_id == str(organization_id),
            ProjectORM.slug == slug,
        )
        return self._session.execute(stmt).first() is not None

    def update(self, project: Project) -> None:
        stmt = (
            update(ProjectORM)
            .where(ProjectORM.id == str(project.project_id))
            .values(
                name=project.name,
                slug=project.slug,
                is_active=project.is_active,
                settings=dict(project.settings),
                updated_at=project.updated_at,
            )
        )
        self._session.execute(stmt)

    def list_for_organization(self, organization_id: UUID) -> list[Project]:
        stmt = (
            select(ProjectORM)
            .where(ProjectORM.organization_id == str(organization_id))
            .order_by(ProjectORM.created_at)
        )
        return [_to_project(row) for row in self._session.execute(stmt).scalars()]

    def list_for_user(self, user_id: UUID) -> list[Project]:
        stmt = (
            select(ProjectORM)
            .join(ProjectMemberORM, ProjectMemberORM.project_id == ProjectORM.id)
            .where(ProjectMemberORM.user_id == str(user_id))
            .order_by(ProjectORM.created_at)
        )
        return [_to_project(row) for row in self._session.execute(stmt).scalars()]


class SqlProjectMemberRepository(ProjectMemberRepository):
    """A SQLAlchemy-backed project-membership repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, member: ProjectMember) -> None:
        self._session.add(
            ProjectMemberORM(
                id=str(member.membership_id),
                project_id=str(member.project_id),
                user_id=str(member.user_id),
                role=member.role.value,
                created_at=member.created_at,
            )
        )
        self._session.flush()

    def get(self, project_id: UUID, user_id: UUID) -> ProjectMember | None:
        row = self._row(project_id, user_id)
        return _to_member(row) if row is not None else None

    def get_role(self, project_id: UUID, user_id: UUID) -> Role | None:
        stmt = select(ProjectMemberORM.role).where(
            ProjectMemberORM.project_id == str(project_id),
            ProjectMemberORM.user_id == str(user_id),
        )
        value = self._session.execute(stmt).scalar_one_or_none()
        return Role(value) if value is not None else None

    def list_for_project(self, project_id: UUID) -> list[ProjectMember]:
        stmt = (
            select(ProjectMemberORM)
            .where(ProjectMemberORM.project_id == str(project_id))
            .order_by(ProjectMemberORM.created_at)
        )
        return [_to_member(row) for row in self._session.execute(stmt).scalars()]

    def update(self, member: ProjectMember) -> None:
        stmt = (
            update(ProjectMemberORM)
            .where(ProjectMemberORM.id == str(member.membership_id))
            .values(role=member.role.value)
        )
        self._session.execute(stmt)

    def remove(self, project_id: UUID, user_id: UUID) -> None:
        stmt = delete(ProjectMemberORM).where(
            ProjectMemberORM.project_id == str(project_id),
            ProjectMemberORM.user_id == str(user_id),
        )
        self._session.execute(stmt)

    def _row(self, project_id: UUID, user_id: UUID) -> ProjectMemberORM | None:
        stmt = select(ProjectMemberORM).where(
            ProjectMemberORM.project_id == str(project_id),
            ProjectMemberORM.user_id == str(user_id),
        )
        return self._session.execute(stmt).scalar_one_or_none()


__all__ = ["SqlProjectRepository", "SqlProjectMemberRepository"]
