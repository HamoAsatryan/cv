"""
cameras/api/router.py
---------------------
The camera endpoints: list/create/read/update/delete plus the operational
controls (start/stop/restart) and a health probe.

Every handler is a thin adapter: it authenticates the caller (bearer token),
enforces the relevant ``camera:*`` permission within the camera's owning project,
delegates to the request-scoped :class:`~cameras.service.CameraService`, and
projects the result onto a response schema. No business logic lives here.

Authorization inherits the project scope, so an organization admin governs a
project's cameras without an explicit per-project membership. Reading requires
``camera:read``; creating ``camera:create``; updating/reconfiguring
``camera:update``; deleting ``camera:delete``; and the operational controls
require ``camera:start`` / ``camera:stop`` / ``camera:restart`` respectively.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from cameras.api.dependencies import (
    CameraServiceDep,
    authorize_camera,
    authorize_project_scope,
)
from cameras.api.schemas import (
    CameraHealthResponse,
    CameraResponse,
    CreateCameraRequest,
    UpdateCameraRequest,
)
from cameras.permissions import (
    CAMERA_CREATE,
    CAMERA_DELETE,
    CAMERA_READ,
    CAMERA_RESTART,
    CAMERA_START,
    CAMERA_STOP,
    CAMERA_UPDATE,
)
from identity_api.dependencies import ContainerDep, CurrentUser, UowDep

router = APIRouter(prefix="/cameras", tags=["cameras"])


@router.get(
    "",
    response_model=list[CameraResponse],
    summary="List cameras",
    description=(
        "List the cameras of a project (requires camera read permission there)."
    ),
)
def list_cameras(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
    project_id: UUID = Query(description="The project whose cameras to list."),
) -> list[CameraResponse]:
    """List the cameras belonging to a project the caller may read."""
    authorize_project_scope(
        container, uow, user=user, project_id=project_id, permission=CAMERA_READ
    )
    return [
        CameraResponse.from_domain(c) for c in cameras.list_for_project(project_id)
    ]


@router.post(
    "",
    response_model=CameraResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a camera",
    description=(
        "Register a camera in a project (requires the create permission there)."
    ),
)
def create_camera(
    body: CreateCameraRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
) -> CameraResponse:
    """Create a camera in a project."""
    authorize_project_scope(
        container,
        uow,
        user=user,
        project_id=body.project_id,
        permission=CAMERA_CREATE,
    )
    camera = cameras.create(
        project_id=body.project_id,
        name=body.name,
        stream_url=body.stream_url,
        type=body.type,
        settings=body.settings.to_domain() if body.settings is not None else None,
        enabled=body.enabled,
    )
    return CameraResponse.from_domain(camera)


@router.get(
    "/{camera_id}",
    response_model=CameraResponse,
    summary="Get a camera",
    description="Fetch one camera (requires read permission).",
)
def get_camera(
    camera_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
) -> CameraResponse:
    """Fetch a single camera the caller may read."""
    camera = cameras.get(camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=CAMERA_READ
    )
    return CameraResponse.from_domain(camera)


@router.patch(
    "/{camera_id}",
    response_model=CameraResponse,
    summary="Update a camera",
    description=(
        "Apply a partial update to a camera's configuration or enabled state "
        "(requires the update permission)."
    ),
)
def update_camera(
    camera_id: UUID,
    body: UpdateCameraRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
) -> CameraResponse:
    """Update a camera's configuration."""
    camera = cameras.get(camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=CAMERA_UPDATE
    )
    updated = cameras.update(
        camera_id,
        name=body.name,
        stream_url=body.stream_url,
        type=body.type,
        settings=body.settings.to_domain() if body.settings is not None else None,
        enabled=body.enabled,
    )
    return CameraResponse.from_domain(updated)


@router.delete(
    "/{camera_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a camera",
    description="Delete a camera (requires the delete permission).",
)
def delete_camera(
    camera_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
) -> None:
    """Delete a camera."""
    camera = cameras.get(camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=CAMERA_DELETE
    )
    cameras.delete(camera_id)


@router.post(
    "/{camera_id}/start",
    response_model=CameraResponse,
    summary="Start a camera",
    description="Start a camera's stream (requires the start permission).",
)
def start_camera(
    camera_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
) -> CameraResponse:
    """Start a camera."""
    camera = cameras.get(camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=CAMERA_START
    )
    return CameraResponse.from_domain(cameras.start(camera_id))


@router.post(
    "/{camera_id}/stop",
    response_model=CameraResponse,
    summary="Stop a camera",
    description="Stop a camera's stream (requires the stop permission).",
)
def stop_camera(
    camera_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
) -> CameraResponse:
    """Stop a camera."""
    camera = cameras.get(camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=CAMERA_STOP
    )
    return CameraResponse.from_domain(cameras.stop(camera_id))


@router.post(
    "/{camera_id}/restart",
    response_model=CameraResponse,
    summary="Restart a camera",
    description="Restart a camera's stream (requires the restart permission).",
)
def restart_camera(
    camera_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
) -> CameraResponse:
    """Restart a camera."""
    camera = cameras.get(camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=CAMERA_RESTART
    )
    return CameraResponse.from_domain(cameras.restart(camera_id))


@router.get(
    "/{camera_id}/health",
    response_model=CameraHealthResponse,
    summary="Camera health",
    description="Return a health snapshot for a camera (requires read permission).",
)
def camera_health(
    camera_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    cameras: CameraServiceDep,
) -> CameraHealthResponse:
    """Return a camera's health snapshot."""
    camera = cameras.get(camera_id)
    authorize_camera(
        container, uow, user=user, camera=camera, permission=CAMERA_READ
    )
    return CameraHealthResponse.from_domain(cameras.health_check(camera_id))


__all__ = ["router"]
