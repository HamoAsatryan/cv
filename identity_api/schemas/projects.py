"""
identity_api/schemas/projects.py
--------------------------------
Request/response schemas for the project endpoints.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from identity.domain.enums import Role

from projects.domain import Project, ProjectMember


class ProjectResponse(BaseModel):
    """The public projection of a :class:`~projects.domain.Project`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    organization_id: UUID
    name: str
    slug: str
    is_active: bool
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, project: Project) -> "ProjectResponse":
        """Project a domain :class:`Project`."""
        return cls(
            id=project.project_id,
            organization_id=project.organization_id,
            name=project.name,
            slug=project.slug,
            is_active=project.is_active,
            settings=dict(project.settings),
            created_at=project.created_at,
            updated_at=project.updated_at,
        )


class CreateProjectRequest(BaseModel):
    """Body for ``POST /projects``."""

    model_config = ConfigDict(frozen=True)

    organization_id: UUID = Field(description="The owning organization.")
    name: str = Field(min_length=1, max_length=255, description="Display name.")
    slug: str | None = Field(
        default=None,
        max_length=255,
        description="Optional slug (unique within the organization).",
    )
    is_active: bool = Field(default=True, description="Whether to create it active.")


class ProjectMemberResponse(BaseModel):
    """The public projection of a project membership."""

    model_config = ConfigDict(frozen=True)

    user_id: UUID
    role: Role
    created_at: datetime

    @classmethod
    def from_domain(cls, member: ProjectMember) -> "ProjectMemberResponse":
        """Project a domain :class:`ProjectMember`."""
        return cls(
            user_id=member.user_id,
            role=member.role,
            created_at=member.created_at,
        )


class AddProjectMemberRequest(BaseModel):
    """Body for ``POST /projects/{project_id}/members``."""

    model_config = ConfigDict(frozen=True)

    user_id: UUID = Field(description="The user to add.")
    role: Role = Field(description="The role to grant within the project.")


__all__ = [
    "ProjectResponse",
    "CreateProjectRequest",
    "ProjectMemberResponse",
    "AddProjectMemberRequest",
]
