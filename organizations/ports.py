"""
organizations/ports.py
----------------------
The persistence ports for the Organizations context.

The service depends only on these abstractions, expressed in domain terms; the
SQLAlchemy adapters implement them. Membership queries (``get_role``,
``list_for_user``) are first-class because they are what the authorization layer
uses to resolve a caller's scoped role.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from identity.domain.enums import Role

from organizations.domain import Organization, OrganizationMember


class OrganizationRepository(ABC):
    """Persists and retrieves the :class:`~organizations.domain.Organization` aggregate."""

    @abstractmethod
    def add(self, organization: Organization) -> None:
        """Persist a new organization."""
        raise NotImplementedError

    @abstractmethod
    def get(self, organization_id: UUID) -> Organization | None:
        """Return the organization with ``organization_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def get_by_slug(self, slug: str) -> Organization | None:
        """Return the organization with ``slug``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def exists_by_slug(self, slug: str) -> bool:
        """Return whether an organization with ``slug`` exists."""
        raise NotImplementedError

    @abstractmethod
    def update(self, organization: Organization) -> None:
        """Persist mutations to an existing organization."""
        raise NotImplementedError

    @abstractmethod
    def list_all(self) -> list[Organization]:
        """Return every organization (super-admin view)."""
        raise NotImplementedError

    @abstractmethod
    def list_for_user(self, user_id: UUID) -> list[Organization]:
        """Return the organizations ``user_id`` is a member of."""
        raise NotImplementedError


class OrganizationMemberRepository(ABC):
    """Persists and retrieves :class:`~organizations.domain.OrganizationMember` records."""

    @abstractmethod
    def add(self, member: OrganizationMember) -> None:
        """Persist a new membership."""
        raise NotImplementedError

    @abstractmethod
    def get(
        self, organization_id: UUID, user_id: UUID
    ) -> OrganizationMember | None:
        """Return the membership of ``user_id`` in ``organization_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def get_role(self, organization_id: UUID, user_id: UUID) -> Role | None:
        """Return the role ``user_id`` holds in ``organization_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def list_for_organization(
        self, organization_id: UUID
    ) -> list[OrganizationMember]:
        """Return every membership of ``organization_id``."""
        raise NotImplementedError

    @abstractmethod
    def update(self, member: OrganizationMember) -> None:
        """Persist a membership mutation (e.g. a role change)."""
        raise NotImplementedError

    @abstractmethod
    def remove(self, organization_id: UUID, user_id: UUID) -> None:
        """Delete the membership of ``user_id`` in ``organization_id`` (idempotent)."""
        raise NotImplementedError


__all__ = ["OrganizationRepository", "OrganizationMemberRepository"]
