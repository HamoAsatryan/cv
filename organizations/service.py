"""
organizations/service.py
------------------------
The :class:`OrganizationService` — the organization and membership use cases.

The service orchestrates the two organization ports and owns no session. When
an organization is created it atomically records the creator as its owner and
seeds an owner membership with the ``ORG_ADMIN`` role, so the owner can manage
the organization immediately. Slugs are unique and derived from the name when
not supplied.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from identity.domain.enums import Role
from identity.ports.clock import Clock

from organizations.domain import Organization, OrganizationMember, slugify
from organizations.errors import (
    DuplicateMembershipError,
    OrganizationAlreadyExistsError,
    OrganizationMemberNotFoundError,
    OrganizationNotFoundError,
)
from organizations.ports import (
    OrganizationMemberRepository,
    OrganizationRepository,
)


class OrganizationService:
    """Organization lifecycle and membership management."""

    def __init__(
        self,
        *,
        organizations: OrganizationRepository,
        members: OrganizationMemberRepository,
        clock: Clock,
    ) -> None:
        self._orgs = organizations
        self._members = members
        self._clock = clock

    # ── Organization lifecycle ────────────────────────────────────────────
    def create(
        self, *, name: str, owner_id: UUID, slug: str | None = None
    ) -> Organization:
        """
        Create an organization owned by ``owner_id`` and seed its owner membership.

        Raises:
            OrganizationAlreadyExistsError: The (supplied or derived) slug is taken.
        """
        resolved_slug = slugify(slug if slug is not None else name)
        if self._orgs.exists_by_slug(resolved_slug):
            raise OrganizationAlreadyExistsError(
                f"organization slug {resolved_slug!r} is already taken"
            )
        now = self._clock.now()
        organization = Organization(
            organization_id=uuid4(),
            name=name.strip(),
            slug=resolved_slug,
            owner_id=owner_id,
            settings={},
            created_at=now,
            updated_at=now,
        )
        self._orgs.add(organization)
        self._members.add(
            OrganizationMember(
                membership_id=uuid4(),
                organization_id=organization.organization_id,
                user_id=owner_id,
                role=Role.ORG_ADMIN,
                created_at=now,
            )
        )
        return organization

    def get(self, organization_id: UUID) -> Organization:
        """
        Return the organization with ``organization_id``.

        Raises:
            OrganizationNotFoundError: No such organization.
        """
        organization = self._orgs.get(organization_id)
        if organization is None:
            raise OrganizationNotFoundError(
                f"no organization with id {organization_id}"
            )
        return organization

    def list_all(self) -> list[Organization]:
        """Return every organization (for a super admin)."""
        return self._orgs.list_all()

    def list_for_user(self, user_id: UUID) -> list[Organization]:
        """Return the organizations ``user_id`` is a member of."""
        return self._orgs.list_for_user(user_id)

    def rename(self, organization_id: UUID, *, name: str) -> Organization:
        """Rename an organization."""
        organization = self.get(organization_id)
        updated = organization.rename(name, now=self._clock.now())
        self._orgs.update(updated)
        return updated

    def update_settings(
        self, organization_id: UUID, *, settings: dict[str, object]
    ) -> Organization:
        """Replace an organization's settings document."""
        organization = self.get(organization_id)
        updated = organization.with_settings(dict(settings), now=self._clock.now())
        self._orgs.update(updated)
        return updated

    def transfer_ownership(
        self, organization_id: UUID, *, new_owner_id: UUID
    ) -> Organization:
        """Transfer ownership; the new owner is ensured to be an org admin."""
        organization = self.get(organization_id)
        now = self._clock.now()
        updated = organization.with_owner(new_owner_id, now=now)
        self._orgs.update(updated)
        existing = self._members.get(organization_id, new_owner_id)
        if existing is None:
            self._members.add(
                OrganizationMember(
                    membership_id=uuid4(),
                    organization_id=organization_id,
                    user_id=new_owner_id,
                    role=Role.ORG_ADMIN,
                    created_at=now,
                )
            )
        elif existing.role is not Role.ORG_ADMIN:
            self._members.update(existing.with_role(Role.ORG_ADMIN))
        return updated

    # ── Membership ────────────────────────────────────────────────────────
    def add_member(
        self, organization_id: UUID, *, user_id: UUID, role: Role
    ) -> OrganizationMember:
        """
        Add ``user_id`` to the organization with ``role``.

        Raises:
            OrganizationNotFoundError: No such organization.
            DuplicateMembershipError: The user is already a member.
        """
        self.get(organization_id)  # existence check
        if self._members.get(organization_id, user_id) is not None:
            raise DuplicateMembershipError(
                "user is already a member of this organization"
            )
        member = OrganizationMember(
            membership_id=uuid4(),
            organization_id=organization_id,
            user_id=user_id,
            role=role,
            created_at=self._clock.now(),
        )
        self._members.add(member)
        return member

    def change_member_role(
        self, organization_id: UUID, *, user_id: UUID, role: Role
    ) -> OrganizationMember:
        """
        Change a member's role.

        Raises:
            OrganizationMemberNotFoundError: The user is not a member.
        """
        member = self._members.get(organization_id, user_id)
        if member is None:
            raise OrganizationMemberNotFoundError(
                "user is not a member of this organization"
            )
        updated = member.with_role(role)
        self._members.update(updated)
        return updated

    def remove_member(self, organization_id: UUID, *, user_id: UUID) -> None:
        """Remove a member (idempotent)."""
        self._members.remove(organization_id, user_id)

    def list_members(self, organization_id: UUID) -> list[OrganizationMember]:
        """Return every membership of the organization."""
        self.get(organization_id)  # existence check
        return self._members.list_for_organization(organization_id)

    def role_of(self, organization_id: UUID, user_id: UUID) -> Role | None:
        """Return the role ``user_id`` holds in the organization, or ``None``."""
        return self._members.get_role(organization_id, user_id)


__all__ = ["OrganizationService"]
