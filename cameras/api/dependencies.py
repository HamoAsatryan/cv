"""
cameras/api/dependencies.py
---------------------------
FastAPI dependency-injection providers for the Camera API.

Authentication, the request-scoped unit of work, and the current user are reused
verbatim from :mod:`identity_api.dependencies` — the camera app stores the
wrapped :class:`~identity_api.container.IdentityContainer` on ``app.state`` under
the same key those providers read, so one transaction spans authentication,
authorization, and the camera mutation. This module adds only the camera-specific
piece: resolving the :class:`~cameras.api.container.CameraContainer` and the
session-bound :class:`~cameras.service.CameraService`, plus a helper that loads a
camera, resolves its owning project, and enforces a project-scoped permission.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from identity.domain.entities import User
from identity.domain.permissions import Permission
from identity.errors import IdentityError

from cameras.api.container import CameraContainer
from cameras.domain import Camera
from cameras.service import CameraService
from identity_api.dependencies import (
    ContainerDep,
    UowDep,
    authorize_project,
)

#: ``app.state`` attribute name for the camera container.
STATE_CAMERA_CONTAINER = "camera_container"


def get_camera_container(request: Request) -> CameraContainer:
    """Return the camera container stored on the application state."""
    container = getattr(request.app.state, STATE_CAMERA_CONTAINER, None)
    if not isinstance(container, CameraContainer):
        raise IdentityError("the camera container is not initialised")
    return container


CameraContainerDep = Annotated[CameraContainer, Depends(get_camera_container)]


def get_camera_service(
    camera_container: CameraContainerDep, uow: UowDep
) -> CameraService:
    """Build the request-scoped camera service bound to the unit of work."""
    return camera_container.camera_service(uow.session)


CameraServiceDep = Annotated[CameraService, Depends(get_camera_service)]


def authorize_camera(
    container: ContainerDep,
    uow: UowDep,
    *,
    user: User,
    camera: Camera,
    permission: Permission,
) -> None:
    """
    Enforce that ``user`` holds ``permission`` on ``camera`` via its project.

    A camera inherits the authorization scope of its owning project: the caller's
    effective roles are their project role and their role in the project's
    organization (so an org admin governs a project's cameras without an explicit
    per-project membership). Delegates the decision to the project authorizer.
    """
    project = container.project_service(uow.session).get(camera.project_id)
    authorize_project(
        container, uow, user=user, project=project, permission=permission
    )


def authorize_project_scope(
    container: ContainerDep,
    uow: UowDep,
    *,
    user: User,
    project_id: UUID,
    permission: Permission,
) -> None:
    """
    Enforce ``permission`` within a project identified by ``project_id``.

    Confirms the project exists (404 via the project service) before the
    permission check, so an unknown project is a not-found rather than a denial.
    """
    project = container.project_service(uow.session).get(project_id)
    authorize_project(
        container, uow, user=user, project=project, permission=permission
    )


__all__ = [
    "STATE_CAMERA_CONTAINER",
    "get_camera_container",
    "get_camera_service",
    "authorize_camera",
    "authorize_project_scope",
    "CameraContainerDep",
    "CameraServiceDep",
]
