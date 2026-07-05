"""
identity_api/routers/organizations.py
-------------------------------------
The organization endpoints: list/create organizations, fetch one, and list/add
members.

Listing returns every organization for a super admin, otherwise only those the
caller is a member of. Any authenticated user may create an organization (they
become its owner and org admin). The remaining endpoints are RBAC-gated: reading
requires ``organization:read`` and managing members requires
``organization:manage_members`` within that organization.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, status

from identity.domain.permissions import ORG_MANAGE_MEMBERS, ORG_READ

from identity_api.dependencies import (
    ContainerDep,
    CurrentUser,
    UowDep,
    authorize_organization,
)
from identity_api.schemas.organizations import (
    AddOrganizationMemberRequest,
    CreateOrganizationRequest,
    OrganizationMemberResponse,
    OrganizationResponse,
)

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get(
    "",
    response_model=list[OrganizationResponse],
    summary="List organizations",
    description=(
        "List organizations visible to the caller: all of them for a super "
        "admin, otherwise those the caller is a member of."
    ),
)
def list_organizations(
    user: CurrentUser, uow: UowDep, container: ContainerDep
) -> list[OrganizationResponse]:
    """List the organizations the caller can see."""
    service = container.organization_service(uow.session)
    organizations = (
        service.list_all()
        if user.is_super_admin
        else service.list_for_user(user.user_id)
    )
    return [OrganizationResponse.from_domain(o) for o in organizations]


@router.post(
    "",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an organization",
    description=(
        "Create an organization owned by the caller, who is seeded as its "
        "organization admin."
    ),
)
def create_organization(
    body: CreateOrganizationRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> OrganizationResponse:
    """Create an organization owned by the caller."""
    organization = container.organization_service(uow.session).create(
        name=body.name, owner_id=user.user_id, slug=body.slug
    )
    return OrganizationResponse.from_domain(organization)


@router.get(
    "/{organization_id}",
    response_model=OrganizationResponse,
    summary="Get an organization",
    description="Fetch one organization (requires membership/read permission).",
)
def get_organization(
    organization_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> OrganizationResponse:
    """Fetch a single organization the caller may read."""
    authorize_organization(
        container,
        uow,
        user=user,
        organization_id=organization_id,
        permission=ORG_READ,
    )
    organization = container.organization_service(uow.session).get(
        organization_id
    )
    return OrganizationResponse.from_domain(organization)


@router.get(
    "/{organization_id}/members",
    response_model=list[OrganizationMemberResponse],
    summary="List organization members",
    description="List an organization's members (requires read permission).",
)
def list_members(
    organization_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> list[OrganizationMemberResponse]:
    """List an organization's members."""
    authorize_organization(
        container,
        uow,
        user=user,
        organization_id=organization_id,
        permission=ORG_READ,
    )
    members = container.organization_service(uow.session).list_members(
        organization_id
    )
    return [OrganizationMemberResponse.from_domain(m) for m in members]


@router.post(
    "/{organization_id}/members",
    response_model=OrganizationMemberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add an organization member",
    description=(
        "Add a user to an organization with a role (requires the "
        "manage-members permission)."
    ),
)
def add_member(
    organization_id: UUID,
    body: AddOrganizationMemberRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> OrganizationMemberResponse:
    """Add a member to an organization."""
    authorize_organization(
        container,
        uow,
        user=user,
        organization_id=organization_id,
        permission=ORG_MANAGE_MEMBERS,
    )
    member = container.organization_service(uow.session).add_member(
        organization_id, user_id=body.user_id, role=body.role
    )
    return OrganizationMemberResponse.from_domain(member)


__all__ = ["router"]
