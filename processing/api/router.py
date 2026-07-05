"""
processing/api/router.py
------------------------
The processing-job endpoints: list/create/read plus the operational controls
(start/stop/restart) and a fused status probe.

Every handler is a thin adapter: it authenticates the caller (bearer token),
enforces the relevant ``processing:*`` permission within the job's owning
project, delegates to the request-scoped
:class:`~processing.service.ProcessingService`, and projects the result onto a
response schema. No business logic lives here.

Authorization inherits the project scope (a job's project is its camera's
project), so an organization admin governs a project's processing jobs without
an explicit per-project membership. Reading (and status) requires
``processing:read``; creating ``processing:create``; and the operational controls
require ``processing:start`` / ``processing:stop`` / ``processing:restart``.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from identity_api.dependencies import ContainerDep, CurrentUser, UowDep

from processing.api.dependencies import (
    ProcessingContainerDep,
    ProcessingServiceDep,
    authorize_job,
)
from processing.api.schemas import (
    CreateProcessingJobRequest,
    ProcessingJobResponse,
    ProcessingStatusResponse,
)
from processing.permissions import (
    PROCESSING_CREATE,
    PROCESSING_READ,
    PROCESSING_RESTART,
    PROCESSING_START,
    PROCESSING_STOP,
)
from cameras.api.dependencies import authorize_project_scope

router = APIRouter(prefix="/processing", tags=["processing"])


@router.get(
    "/jobs",
    response_model=list[ProcessingJobResponse],
    summary="List processing jobs",
    description=(
        "List a project's processing jobs (requires processing read permission "
        "there). Optionally filter to a single camera."
    ),
)
def list_jobs(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    processing: ProcessingServiceDep,
    project_id: UUID = Query(description="The project whose jobs to list."),
    camera_id: UUID | None = Query(
        default=None, description="Optionally restrict to one camera."
    ),
) -> list[ProcessingJobResponse]:
    """List the processing jobs belonging to a project the caller may read."""
    authorize_project_scope(
        container, uow, user=user, project_id=project_id, permission=PROCESSING_READ
    )
    if camera_id is not None:
        jobs = [
            job
            for job in processing.list_for_camera(camera_id)
            if job.project_id == project_id
        ]
    else:
        jobs = processing.list_for_project(project_id)
    return [ProcessingJobResponse.from_domain(job) for job in jobs]


@router.post(
    "/jobs",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a processing job",
    description=(
        "Attach a processing job to a camera (requires the create permission in "
        "the camera's project)."
    ),
)
def create_job(
    body: CreateProcessingJobRequest,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    processing_container: ProcessingContainerDep,
    processing: ProcessingServiceDep,
) -> ProcessingJobResponse:
    """Create a processing job attached to a camera."""
    # Resolve the camera to authorize within its project (404 if unknown).
    camera = processing_container.camera_service(uow.session).get(body.camera_id)
    authorize_project_scope(
        container,
        uow,
        user=user,
        project_id=camera.project_id,
        permission=PROCESSING_CREATE,
    )
    job = processing.create(
        camera_id=body.camera_id,
        name=body.name,
        profile=body.resolve_profile(),
    )
    return ProcessingJobResponse.from_domain(job)


@router.get(
    "/jobs/{job_id}",
    response_model=ProcessingJobResponse,
    summary="Get a processing job",
    description="Fetch one processing job (requires read permission).",
)
def get_job(
    job_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    processing: ProcessingServiceDep,
) -> ProcessingJobResponse:
    """Fetch a single processing job the caller may read."""
    job = processing.get(job_id)
    authorize_job(container, uow, user=user, job=job, permission=PROCESSING_READ)
    return ProcessingJobResponse.from_domain(job)


@router.post(
    "/jobs/{job_id}/start",
    response_model=ProcessingStatusResponse,
    summary="Start a processing job",
    description="Start a job's processing run (requires the start permission).",
)
def start_job(
    job_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    processing: ProcessingServiceDep,
) -> ProcessingStatusResponse:
    """Start a processing job."""
    job = processing.get(job_id)
    authorize_job(container, uow, user=user, job=job, permission=PROCESSING_START)
    return ProcessingStatusResponse.from_domain(processing.start(job_id))


@router.post(
    "/jobs/{job_id}/stop",
    response_model=ProcessingStatusResponse,
    summary="Stop a processing job",
    description="Stop a job's processing run (requires the stop permission).",
)
def stop_job(
    job_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    processing: ProcessingServiceDep,
) -> ProcessingStatusResponse:
    """Stop a processing job."""
    job = processing.get(job_id)
    authorize_job(container, uow, user=user, job=job, permission=PROCESSING_STOP)
    return ProcessingStatusResponse.from_domain(processing.stop(job_id))


@router.post(
    "/jobs/{job_id}/restart",
    response_model=ProcessingStatusResponse,
    summary="Restart a processing job",
    description="Restart a job's processing run (requires the restart permission).",
)
def restart_job(
    job_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    processing: ProcessingServiceDep,
) -> ProcessingStatusResponse:
    """Restart a processing job."""
    job = processing.get(job_id)
    authorize_job(container, uow, user=user, job=job, permission=PROCESSING_RESTART)
    return ProcessingStatusResponse.from_domain(processing.restart(job_id))


@router.get(
    "/jobs/{job_id}/status",
    response_model=ProcessingStatusResponse,
    summary="Processing job status",
    description=(
        "Return the fused status of a job — persisted record, live runtime "
        "session, and health (requires read permission)."
    ),
)
def job_status(
    job_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    processing: ProcessingServiceDep,
) -> ProcessingStatusResponse:
    """Return a processing job's fused status."""
    job = processing.get(job_id)
    authorize_job(container, uow, user=user, job=job, permission=PROCESSING_READ)
    return ProcessingStatusResponse.from_domain(processing.status(job_id))


__all__ = ["router"]
