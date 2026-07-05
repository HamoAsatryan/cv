"""
projects/errors.py
------------------
The Projects context's domain-typed exception hierarchy.

Hierarchy::

    ProjectError                       (base)
    ├── ProjectNotFoundError           (no such project)
    ├── ProjectAlreadyExistsError      (slug already taken within the org)
    ├── ProjectMemberNotFoundError     (user is not a member)
    └── DuplicateProjectMembershipError (user is already a member)
"""

from __future__ import annotations


class ProjectError(Exception):
    """Base class for every failure raised by the Projects context."""


class ProjectNotFoundError(ProjectError):
    """No project matched the supplied identifier."""


class ProjectAlreadyExistsError(ProjectError):
    """A project with the supplied slug already exists in the organization."""


class ProjectMemberNotFoundError(ProjectError):
    """The user is not a member of the project."""


class DuplicateProjectMembershipError(ProjectError):
    """The user is already a member of the project."""


__all__ = [
    "ProjectError",
    "ProjectNotFoundError",
    "ProjectAlreadyExistsError",
    "ProjectMemberNotFoundError",
    "DuplicateProjectMembershipError",
]
