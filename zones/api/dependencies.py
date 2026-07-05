"""
zones/api/dependencies.py
-------------------------
FastAPI dependency-injection providers for the Zone API.

Authentication, the request-scoped unit of work, the current user, and the
camera service (used to resolve a zone's owning camera) are reused verbatim from
:mod:`identity_api.dependencies` and :mod:`cameras.api.dependencies` — the zone
app stores the wrapped containers on ``app.state`` under the same keys those
providers read, so one transaction spans authentication, authorization, and the
zone mutation. This module adds only the zone-specific pieces: resolving the
:class:`~zones.api.container.ZoneContainer` and the session-bound
:class:`~zones.service.ZoneService`, plus helpers that resolve a zone's (or a
camera's) owning project and enforce a project-scoped permission.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from cameras.api.dependencies import CameraServiceDep, authorize_camera
from cameras.service import CameraService
from identity.domain.entities import User
from identity.domain.permissions import Permission
from identity.errors import IdentityError
from identity_api.dependencies import ContainerDep, UowDep

from zones.api.container import ZoneContainer
from zones.domain import Zone
from zones.service import ZoneService

#: ``app.state`` attribute name for the zone container.
STATE_ZONE_CONTAINER = "zone_container"


def get_zone_container(request: Request) -> ZoneContainer:
    """Return the zone container stored on the application state."""
    container = getattr(request.app.state, STATE_ZONE_CONTAINER, None)
    if not isinstance(container, ZoneContainer):
        raise IdentityError("the zone container is not initialised")
    return container


ZoneContainerDep = Annotated[ZoneContainer, Depends(get_zone_container)]


def get_zone_service(zone_container: ZoneContainerDep, uow: UowDep) -> ZoneService:
    """Build the request-scoped zone service bound to the unit of work."""
    return zone_container.zone_service(uow.session)


ZoneServiceDep = Annotated[ZoneService, Depends(get_zone_service)]


def authorize_zone(
    container: ContainerDep,
    uow: UowDep,
    cameras: CameraService,
    *,
    user: User,
    zone: Zone,
    permission: Permission,
) -> None:
    """
    Enforce that ``user`` holds ``permission`` on ``zone`` via its camera.

    A zone inherits the authorization scope of its owning camera, which in turn
    inherits its owning project's scope: the caller's effective roles are their
    project role and their role in the project's organization. Delegates the
    decision to the camera authorizer after resolving the owning camera.
    """
    camera = cameras.get(zone.camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=permission
    )


def authorize_camera_scope(
    container: ContainerDep,
    uow: UowDep,
    cameras: CameraService,
    *,
    user: User,
    camera_id: UUID,
    permission: Permission,
) -> None:
    """
    Enforce ``permission`` within the project owning a camera.

    Confirms the camera exists (404 via the camera service) before the
    permission check, so an unknown camera is a not-found rather than a denial.
    """
    camera = cameras.get(camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=permission
    )


__all__ = [
    "STATE_ZONE_CONTAINER",
    "get_zone_container",
    "get_zone_service",
    "authorize_zone",
    "authorize_camera_scope",
    "ZoneContainerDep",
    "ZoneServiceDep",
    "CameraServiceDep",
]
