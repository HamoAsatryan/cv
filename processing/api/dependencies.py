"""
processing/api/dependencies.py
------------------------------
FastAPI dependency-injection providers for the Processing API.

Authentication, the request-scoped unit of work, and the current user are reused
verbatim from :mod:`identity_api.dependencies`; the project-scoped authorization
helper is reused from :mod:`cameras.api.dependencies` (a processing job inherits
the authorization scope of its camera's project). This module adds only the
processing-specific pieces: resolving the
:class:`~processing.api.container.ProcessingContainer`, the session-bound
:class:`~processing.service.ProcessingService`, and a helper that enforces a
permission within a job's owning project.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from cameras.api.dependencies import authorize_project_scope
from identity.domain.entities import User
from identity.domain.permissions import Permission
from identity.errors import IdentityError
from identity_api.dependencies import ContainerDep, UowDep

from processing.api.container import ProcessingContainer
from processing.domain import ProcessingJob
from processing.service import ProcessingService

#: ``app.state`` attribute name for the processing container.
STATE_PROCESSING_CONTAINER = "processing_container"


def get_processing_container(request: Request) -> ProcessingContainer:
    """Return the processing container stored on the application state."""
    container = getattr(request.app.state, STATE_PROCESSING_CONTAINER, None)
    if not isinstance(container, ProcessingContainer):
        raise IdentityError("the processing container is not initialised")
    return container


ProcessingContainerDep = Annotated[
    ProcessingContainer, Depends(get_processing_container)
]


def get_processing_service(
    processing_container: ProcessingContainerDep, uow: UowDep
) -> ProcessingService:
    """Build the request-scoped processing service bound to the unit of work."""
    return processing_container.processing_service(uow.session)


ProcessingServiceDep = Annotated[
    ProcessingService, Depends(get_processing_service)
]


def authorize_job(
    container: ContainerDep,
    uow: UowDep,
    *,
    user: User,
    job: ProcessingJob,
    permission: Permission,
) -> None:
    """
    Enforce that ``user`` holds ``permission`` on ``job`` via its project.

    A job inherits the authorization scope of its owning project (the same
    project as its camera), so the decision reduces to the project-scoped check
    reused from the Cameras context.
    """
    authorize_project_scope(
        container, uow, user=user, project_id=job.project_id, permission=permission
    )


__all__ = [
    "STATE_PROCESSING_CONTAINER",
    "get_processing_container",
    "get_processing_service",
    "authorize_job",
    "ProcessingContainerDep",
    "ProcessingServiceDep",
]
