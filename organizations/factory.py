"""
organizations/factory.py
------------------------
Composition helper for the Organizations context: build an
:class:`~organizations.service.OrganizationService` bound to a session.

The service needs a session-bound pair of repositories plus the shared clock
(reused from the Identity layer so the whole platform keeps one time source).
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from identity.ports.clock import Clock

from organizations.repository import (
    SqlOrganizationMemberRepository,
    SqlOrganizationRepository,
)
from organizations.service import OrganizationService


def build_organization_service(
    session: Session, *, clock: Clock
) -> OrganizationService:
    """Build an :class:`OrganizationService` bound to ``session``."""
    return OrganizationService(
        organizations=SqlOrganizationRepository(session),
        members=SqlOrganizationMemberRepository(session),
        clock=clock,
    )


__all__ = ["build_organization_service"]
