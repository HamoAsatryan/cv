"""
projects
--------
The Projects bounded context: multiple projects per organization, each with
settings, members, and an activation flag.

It depends on the Identity foundation and the Organizations context but never on
any frozen analytics subsystem. Consumers use this facade and the service
abstraction.
"""

from __future__ import annotations

from projects.domain import Project, ProjectMember
from projects.errors import (
    DuplicateProjectMembershipError,
    ProjectAlreadyExistsError,
    ProjectError,
    ProjectMemberNotFoundError,
    ProjectNotFoundError,
)
from projects.factory import build_project_service
from projects.orm import ProjectMemberORM, ProjectORM
from projects.ports import ProjectMemberRepository, ProjectRepository
from projects.service import ProjectService

__all__ = [
    "Project",
    "ProjectMember",
    "ProjectError",
    "ProjectNotFoundError",
    "ProjectAlreadyExistsError",
    "ProjectMemberNotFoundError",
    "DuplicateProjectMembershipError",
    "ProjectRepository",
    "ProjectMemberRepository",
    "ProjectService",
    "ProjectORM",
    "ProjectMemberORM",
    "build_project_service",
]
