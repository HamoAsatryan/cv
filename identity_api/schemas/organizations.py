"""
identity_api/schemas/organizations.py
-------------------------------------
Request/response schemas for the organization endpoints.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from identity.domain.enums import Role

from organizations.domain import Organization, OrganizationMember


class OrganizationResponse(BaseModel):
    """The public projection of an :class:`~organizations.domain.Organization`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    name: str
    slug: str
    owner_id: UUID
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, organization: Organization) -> "OrganizationResponse":
        """Project a domain :class:`Organization`."""
        return cls(
            id=organization.organization_id,
            name=organization.name,
            slug=organization.slug,
            owner_id=organization.owner_id,
            settings=dict(organization.settings),
            created_at=organization.created_at,
            updated_at=organization.updated_at,
        )


class CreateOrganizationRequest(BaseModel):
    """Body for ``POST /organizations``."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, max_length=255, description="Display name.")
    slug: str | None = Field(
        default=None,
        max_length=255,
        description="Optional URL-safe slug (derived from the name if omitted).",
    )


class OrganizationMemberResponse(BaseModel):
    """The public projection of an organization membership."""

    model_config = ConfigDict(frozen=True)

    user_id: UUID
    role: Role
    created_at: datetime

    @classmethod
    def from_domain(
        cls, member: OrganizationMember
    ) -> "OrganizationMemberResponse":
        """Project a domain :class:`OrganizationMember`."""
        return cls(
            user_id=member.user_id,
            role=member.role,
            created_at=member.created_at,
        )


class AddOrganizationMemberRequest(BaseModel):
    """Body for ``POST /organizations/{organization_id}/members``."""

    model_config = ConfigDict(frozen=True)

    user_id: UUID = Field(description="The user to add.")
    role: Role = Field(description="The role to grant within the organization.")


__all__ = [
    "OrganizationResponse",
    "CreateOrganizationRequest",
    "OrganizationMemberResponse",
    "AddOrganizationMemberRequest",
]
