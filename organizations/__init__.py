"""
organizations
-------------
The Organizations bounded context: organizations (tenants), their settings,
ownership, and members.

It depends on the Identity foundation (for :class:`~identity.domain.enums.Role`,
the clock, and the shared persistence ``Base``) but never on any frozen
analytics subsystem. Consumers use this facade and the service abstraction.
"""

from __future__ import annotations

from organizations.domain import Organization, OrganizationMember, slugify
from organizations.errors import (
    DuplicateMembershipError,
    OrganizationAlreadyExistsError,
    OrganizationError,
    OrganizationMemberNotFoundError,
    OrganizationNotFoundError,
)
from organizations.factory import build_organization_service
from organizations.orm import OrganizationMemberORM, OrganizationORM
from organizations.ports import (
    OrganizationMemberRepository,
    OrganizationRepository,
)
from organizations.service import OrganizationService

__all__ = [
    "Organization",
    "OrganizationMember",
    "slugify",
    "OrganizationError",
    "OrganizationNotFoundError",
    "OrganizationAlreadyExistsError",
    "OrganizationMemberNotFoundError",
    "DuplicateMembershipError",
    "OrganizationRepository",
    "OrganizationMemberRepository",
    "OrganizationService",
    "OrganizationORM",
    "OrganizationMemberORM",
    "build_organization_service",
]
