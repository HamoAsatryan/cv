"""
identity_api/routers/projects.py
--------------------------------
The project endpoints: list/create projects, fetch one, activate/deactivate, and
add members.

Project authorization inherits the organization role, so an organization admin
governs its projects without an explicit per-project membership. Creating a
project requires ``project:create`` in the target organization; activation
requires ``project:activate``; adding members requires
``project:manage_members``; reading requires ``project:read``.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from identity.domain.permissions import (
    ORG_READ,
    PROJECT_ACTIVATE,
    PROJECT_CREATE,
    PROJECT_MANAGE_MEMBERS,
    PROJECT_READ,
)

from identity_api.dependencies import (
    ContainerDep,
    CurrentUser,
    UowDep,
    authorize_organization,
    authorize_project,
)
from identity_api.schemas.projects import (
    AddProjectMemberRequest,
    CreateProjectRequest,
    ProjectMemberResponse,
    ProjectResponse,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get(
    "",
    response_model=list[ProjectResponse],
    summary="List projects",
    description=(
        "List projects. With `organization_id`, list that organization's "
        "projects (requires read permission there); without it, list the "
        "projects the caller is a member of."
    ),
)
def list_projects(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    organization_id: UUID | None = Query(
        default=None, description="Restrict to one organization's projects."
    ),
) -> list[ProjectResponse]:
    """List projects for an organization or for the caller."""
    service = container.project_service(uow.session)
    if organization_id is not None:
        authorize_organization(
            container,
            uow,
            user=user,
            organization_id=organization_id,
            permission=ORG_READ,
        )
        projects = service.list_for_organization(organization_id)
    else:
        projects = service.list_for_user(user.user_id)
    return [ProjectResponse.from_domain(p) for p in projects]


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a project",
    description=(
        "Create a project in an organization (requires the create permission "
        "there). The caller is seeded as the project's manager."
    ),
)
def create_project(
    body: CreateProjectRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> ProjectResponse:
    """Create a project in an organization."""
    # Confirm the organization exists (404) before the permission check.
    container.organization_service(uow.session).get(body.organization_id)
    authorize_organization(
        container,
        uow,
        user=user,
        organization_id=body.organization_id,
        permission=PROJECT_CREATE,
    )
    project = container.project_service(uow.session).create(
        organization_id=body.organization_id,
        name=body.name,
        creator_id=user.user_id,
        slug=body.slug,
        is_active=body.is_active,
    )
    return ProjectResponse.from_domain(project)


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Get a project",
    description="Fetch one project (requires read permission).",
)
def get_project(
    project_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> ProjectResponse:
    """Fetch a single project the caller may read."""
    project = container.project_service(uow.session).get(project_id)
    authorize_project(
        container, uow, user=user, project=project, permission=PROJECT_READ
    )
    return ProjectResponse.from_domain(project)


@router.post(
    "/{project_id}/activate",
    response_model=ProjectResponse,
    summary="Activate a project",
    description="Mark a project active (requires the activate permission).",
)
def activate_project(
    project_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> ProjectResponse:
    """Activate a project."""
    service = container.project_service(uow.session)
    project = service.get(project_id)
    authorize_project(
        container, uow, user=user, project=project, permission=PROJECT_ACTIVATE
    )
    return ProjectResponse.from_domain(service.activate(project_id))


@router.post(
    "/{project_id}/deactivate",
    response_model=ProjectResponse,
    summary="Deactivate a project",
    description="Mark a project inactive (requires the activate permission).",
)
def deactivate_project(
    project_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> ProjectResponse:
    """Deactivate a project."""
    service = container.project_service(uow.session)
    project = service.get(project_id)
    authorize_project(
        container, uow, user=user, project=project, permission=PROJECT_ACTIVATE
    )
    return ProjectResponse.from_domain(service.deactivate(project_id))


@router.post(
    "/{project_id}/members",
    response_model=ProjectMemberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a project member",
    description=(
        "Add a user to a project with a role (requires the manage-members "
        "permission)."
    ),
)
def add_member(
    project_id: UUID,
    body: AddProjectMemberRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
) -> ProjectMemberResponse:
    """Add a member to a project."""
    service = container.project_service(uow.session)
    project = service.get(project_id)
    authorize_project(
        container,
        uow,
        user=user,
        project=project,
        permission=PROJECT_MANAGE_MEMBERS,
    )
    member = service.add_member(project_id, user_id=body.user_id, role=body.role)
    return ProjectMemberResponse.from_domain(member)


__all__ = ["router"]
