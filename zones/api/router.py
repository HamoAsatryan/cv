"""
zones/api/router.py
-------------------
The zone endpoints: list/create/read/update/delete plus the lifecycle controls
(enable/disable) and clone.

Every handler is a thin adapter: it authenticates the caller (bearer token),
enforces the relevant ``zone:*`` permission within the owning camera's project,
delegates to the request-scoped :class:`~zones.service.ZoneService`, and projects
the result onto a response schema. No business logic lives here.

Authorization inherits the camera → project scope, so an organization admin
governs a project's zones without an explicit per-project membership. Reading
requires ``zone:read``; creating and cloning ``zone:create``; updating
``zone:update``; deleting ``zone:delete``. Enable/disable are configuration
changes and require ``zone:update``.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from cameras.api.dependencies import CameraServiceDep
from identity_api.dependencies import ContainerDep, CurrentUser, UowDep

from zones.api.dependencies import (
    ZoneServiceDep,
    authorize_camera_scope,
    authorize_zone,
)
from zones.api.schemas import (
    CloneZoneRequest,
    CreateZoneRequest,
    UpdateZoneRequest,
    ZoneResponse,
)
from zones.permissions import (
    ZONE_CREATE,
    ZONE_DELETE,
    ZONE_READ,
    ZONE_UPDATE,
)

router = APIRouter(prefix="/zones", tags=["zones"])


@router.get(
    "",
    response_model=list[ZoneResponse],
    summary="List zones",
    description=(
        "List the zones of a camera (requires zone read permission there)."
    ),
)
def list_zones(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    zones: ZoneServiceDep,
    camera_id: UUID = Query(description="The camera whose zones to list."),
) -> list[ZoneResponse]:
    """List the zones belonging to a camera the caller may read."""
    authorize_camera_scope(
        container, uow, cameras, user=user, camera_id=camera_id, permission=ZONE_READ
    )
    return [ZoneResponse.from_domain(z) for z in zones.list_for_camera(camera_id)]


@router.post(
    "",
    response_model=ZoneResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a zone",
    description=(
        "Define a zone on a camera (requires the create permission there)."
    ),
)
def create_zone(
    body: CreateZoneRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    zones: ZoneServiceDep,
) -> ZoneResponse:
    """Create a zone on a camera."""
    authorize_camera_scope(
        container,
        uow,
        cameras,
        user=user,
        camera_id=body.camera_id,
        permission=ZONE_CREATE,
    )
    zone = zones.create(
        camera_id=body.camera_id,
        name=body.name,
        type=body.type,
        polygon=body.polygon_to_domain(),
        shape=body.shape,
        settings=body.settings.to_domain() if body.settings is not None else None,
        enabled=body.enabled,
    )
    return ZoneResponse.from_domain(zone)


@router.get(
    "/{zone_id}",
    response_model=ZoneResponse,
    summary="Get a zone",
    description="Fetch one zone (requires read permission).",
)
def get_zone(
    zone_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    zones: ZoneServiceDep,
) -> ZoneResponse:
    """Fetch a single zone the caller may read."""
    zone = zones.get(zone_id)
    authorize_zone(
        container, uow, cameras, user=user, zone=zone, permission=ZONE_READ
    )
    return ZoneResponse.from_domain(zone)


@router.patch(
    "/{zone_id}",
    response_model=ZoneResponse,
    summary="Update a zone",
    description=(
        "Apply a partial update to a zone's configuration, geometry, or enabled "
        "state (requires the update permission)."
    ),
)
def update_zone(
    zone_id: UUID,
    body: UpdateZoneRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    zones: ZoneServiceDep,
) -> ZoneResponse:
    """Update a zone's configuration or geometry."""
    zone = zones.get(zone_id)
    authorize_zone(
        container, uow, cameras, user=user, zone=zone, permission=ZONE_UPDATE
    )
    updated = zones.update(
        zone_id,
        name=body.name,
        type=body.type,
        polygon=body.polygon_to_domain(),
        settings=body.settings.to_domain() if body.settings is not None else None,
        enabled=body.enabled,
    )
    return ZoneResponse.from_domain(updated)


@router.delete(
    "/{zone_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a zone",
    description="Delete a zone (requires the delete permission).",
)
def delete_zone(
    zone_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    zones: ZoneServiceDep,
) -> None:
    """Delete a zone."""
    zone = zones.get(zone_id)
    authorize_zone(
        container, uow, cameras, user=user, zone=zone, permission=ZONE_DELETE
    )
    zones.delete(zone_id)


@router.post(
    "/{zone_id}/enable",
    response_model=ZoneResponse,
    summary="Enable a zone",
    description="Enable (activate) a zone (requires the update permission).",
)
def enable_zone(
    zone_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    zones: ZoneServiceDep,
) -> ZoneResponse:
    """Enable a zone."""
    zone = zones.get(zone_id)
    authorize_zone(
        container, uow, cameras, user=user, zone=zone, permission=ZONE_UPDATE
    )
    return ZoneResponse.from_domain(zones.enable(zone_id))


@router.post(
    "/{zone_id}/disable",
    response_model=ZoneResponse,
    summary="Disable a zone",
    description="Disable a zone (requires the update permission).",
)
def disable_zone(
    zone_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    zones: ZoneServiceDep,
) -> ZoneResponse:
    """Disable a zone."""
    zone = zones.get(zone_id)
    authorize_zone(
        container, uow, cameras, user=user, zone=zone, permission=ZONE_UPDATE
    )
    return ZoneResponse.from_domain(zones.disable(zone_id))


@router.post(
    "/{zone_id}/clone",
    response_model=ZoneResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Clone a zone",
    description=(
        "Duplicate a zone on the same camera (requires the create permission)."
    ),
)
def clone_zone(
    zone_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    zones: ZoneServiceDep,
    body: CloneZoneRequest | None = None,
) -> ZoneResponse:
    """Clone a zone on the same camera."""
    zone = zones.get(zone_id)
    authorize_zone(
        container, uow, cameras, user=user, zone=zone, permission=ZONE_CREATE
    )
    name = body.name if body is not None else None
    return ZoneResponse.from_domain(zones.clone(zone_id, name=name))


__all__ = ["router"]
