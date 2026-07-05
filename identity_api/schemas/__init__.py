"""
identity_api.schemas
--------------------
Pydantic v2 wire schemas for the Identity API. Requests validate client input;
responses project the framework-free domain objects onto JSON. Password hashes
are never projected.
"""

from __future__ import annotations

from identity_api.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)
from identity_api.schemas.organizations import (
    AddOrganizationMemberRequest,
    CreateOrganizationRequest,
    OrganizationMemberResponse,
    OrganizationResponse,
)
from identity_api.schemas.projects import (
    AddProjectMemberRequest,
    CreateProjectRequest,
    ProjectMemberResponse,
    ProjectResponse,
)
from identity_api.schemas.users import (
    ChangePasswordRequest,
    UpdateProfileRequest,
    UserResponse,
)

__all__ = [
    "RegisterRequest",
    "LoginRequest",
    "RefreshRequest",
    "LogoutRequest",
    "TokenResponse",
    "UserResponse",
    "UpdateProfileRequest",
    "ChangePasswordRequest",
    "OrganizationResponse",
    "CreateOrganizationRequest",
    "OrganizationMemberResponse",
    "AddOrganizationMemberRequest",
    "ProjectResponse",
    "CreateProjectRequest",
    "ProjectMemberResponse",
    "AddProjectMemberRequest",
]
