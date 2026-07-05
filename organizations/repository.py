"""
organizations/repository.py
---------------------------
SQLAlchemy adapters implementing the Organizations persistence ports.

Each adapter is bound to a request's :class:`~sqlalchemy.orm.Session` and maps
between the ORM rows and the framework-free domain aggregates. ``list_for_user``
joins the membership table so a user only ever sees the organizations they
belong to.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from identity.domain.enums import Role
from identity.infrastructure.mapping import ensure_utc

from organizations.domain import Organization, OrganizationMember
from organizations.orm import OrganizationMemberORM, OrganizationORM
from organizations.ports import (
    OrganizationMemberRepository,
    OrganizationRepository,
)


def _to_org(row: OrganizationORM) -> Organization:
    return Organization(
        organization_id=UUID(row.id),
        name=row.name,
        slug=row.slug,
        owner_id=UUID(row.owner_id),
        settings=dict(row.settings),
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
    )


def _to_member(row: OrganizationMemberORM) -> OrganizationMember:
    return OrganizationMember(
        membership_id=UUID(row.id),
        organization_id=UUID(row.organization_id),
        user_id=UUID(row.user_id),
        role=Role(row.role),
        created_at=ensure_utc(row.created_at),
    )


class SqlOrganizationRepository(OrganizationRepository):
    """A SQLAlchemy-backed organization repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, organization: Organization) -> None:
        self._session.add(
            OrganizationORM(
                id=str(organization.organization_id),
                name=organization.name,
                slug=organization.slug,
                owner_id=str(organization.owner_id),
                settings=dict(organization.settings),
                created_at=organization.created_at,
                updated_at=organization.updated_at,
            )
        )
        self._session.flush()

    def get(self, organization_id: UUID) -> Organization | None:
        row = self._session.get(OrganizationORM, str(organization_id))
        return _to_org(row) if row is not None else None

    def get_by_slug(self, slug: str) -> Organization | None:
        stmt = select(OrganizationORM).where(OrganizationORM.slug == slug)
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_org(row) if row is not None else None

    def exists_by_slug(self, slug: str) -> bool:
        stmt = select(OrganizationORM.id).where(OrganizationORM.slug == slug)
        return self._session.execute(stmt).first() is not None

    def update(self, organization: Organization) -> None:
        stmt = (
            update(OrganizationORM)
            .where(OrganizationORM.id == str(organization.organization_id))
            .values(
                name=organization.name,
                slug=organization.slug,
                owner_id=str(organization.owner_id),
                settings=dict(organization.settings),
                updated_at=organization.updated_at,
            )
        )
        self._session.execute(stmt)

    def list_all(self) -> list[Organization]:
        stmt = select(OrganizationORM).order_by(OrganizationORM.created_at)
        return [_to_org(row) for row in self._session.execute(stmt).scalars()]

    def list_for_user(self, user_id: UUID) -> list[Organization]:
        stmt = (
            select(OrganizationORM)
            .join(
                OrganizationMemberORM,
                OrganizationMemberORM.organization_id == OrganizationORM.id,
            )
            .where(OrganizationMemberORM.user_id == str(user_id))
            .order_by(OrganizationORM.created_at)
        )
        return [_to_org(row) for row in self._session.execute(stmt).scalars()]


class SqlOrganizationMemberRepository(OrganizationMemberRepository):
    """A SQLAlchemy-backed organization-membership repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, member: OrganizationMember) -> None:
        self._session.add(
            OrganizationMemberORM(
                id=str(member.membership_id),
                organization_id=str(member.organization_id),
                user_id=str(member.user_id),
                role=member.role.value,
                created_at=member.created_at,
            )
        )
        self._session.flush()

    def get(
        self, organization_id: UUID, user_id: UUID
    ) -> OrganizationMember | None:
        row = self._row(organization_id, user_id)
        return _to_member(row) if row is not None else None

    def get_role(self, organization_id: UUID, user_id: UUID) -> Role | None:
        stmt = select(OrganizationMemberORM.role).where(
            OrganizationMemberORM.organization_id == str(organization_id),
            OrganizationMemberORM.user_id == str(user_id),
        )
        value = self._session.execute(stmt).scalar_one_or_none()
        return Role(value) if value is not None else None

    def list_for_organization(
        self, organization_id: UUID
    ) -> list[OrganizationMember]:
        stmt = (
            select(OrganizationMemberORM)
            .where(
                OrganizationMemberORM.organization_id == str(organization_id)
            )
            .order_by(OrganizationMemberORM.created_at)
        )
        return [_to_member(row) for row in self._session.execute(stmt).scalars()]

    def update(self, member: OrganizationMember) -> None:
        stmt = (
            update(OrganizationMemberORM)
            .where(OrganizationMemberORM.id == str(member.membership_id))
            .values(role=member.role.value)
        )
        self._session.execute(stmt)

    def remove(self, organization_id: UUID, user_id: UUID) -> None:
        stmt = delete(OrganizationMemberORM).where(
            OrganizationMemberORM.organization_id == str(organization_id),
            OrganizationMemberORM.user_id == str(user_id),
        )
        self._session.execute(stmt)

    def _row(
        self, organization_id: UUID, user_id: UUID
    ) -> OrganizationMemberORM | None:
        stmt = select(OrganizationMemberORM).where(
            OrganizationMemberORM.organization_id == str(organization_id),
            OrganizationMemberORM.user_id == str(user_id),
        )
        return self._session.execute(stmt).scalar_one_or_none()


__all__ = [
    "SqlOrganizationRepository",
    "SqlOrganizationMemberRepository",
]
