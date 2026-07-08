"""
video_analysis/api/dependencies.py
----------------------------------
FastAPI dependency-injection providers for the Video Analysis API.

Authentication, the request-scoped unit of work, and the current user are reused
verbatim from :mod:`identity_api.dependencies`; the project-scoped authorization
helper is reused from :mod:`cameras.api.dependencies` (an uploaded video is
authorized within its owning project, exactly like a camera or a processing job).
This module adds only the video-specific pieces: resolving the
:class:`~video_analysis.api.container.VideoAnalysisContainer`, the session-bound
:class:`~video_analysis.service.VideoAnalysisService`, and a helper that enforces
a permission within an uploaded video's owning project.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from cameras.api.dependencies import authorize_project_scope
from identity.domain.entities import User
from identity.domain.permissions import Permission
from identity.errors import IdentityError
from identity_api.dependencies import ContainerDep, UowDep

from video_analysis.api.container import VideoAnalysisContainer
from video_analysis.domain import UploadedVideo
from video_analysis.service import VideoAnalysisService

#: ``app.state`` attribute name for the video-analysis container.
STATE_VIDEO_CONTAINER = "video_analysis_container"


def get_video_container(request: Request) -> VideoAnalysisContainer:
    """Return the video-analysis container stored on the application state."""
    container = getattr(request.app.state, STATE_VIDEO_CONTAINER, None)
    if not isinstance(container, VideoAnalysisContainer):
        raise IdentityError("the video analysis container is not initialised")
    return container


VideoContainerDep = Annotated[
    VideoAnalysisContainer, Depends(get_video_container)
]


def get_video_service(
    video_container: VideoContainerDep, uow: UowDep
) -> VideoAnalysisService:
    """Build the request-scoped video-analysis service bound to the unit of work."""
    return video_container.video_analysis_service(uow.session)


VideoServiceDep = Annotated[VideoAnalysisService, Depends(get_video_service)]


def authorize_video(
    container: ContainerDep,
    uow: UowDep,
    *,
    user: User,
    video: UploadedVideo,
    permission: Permission,
) -> None:
    """
    Enforce that ``user`` holds ``permission`` on ``video`` via its project.

    An uploaded video inherits the authorization scope of its owning project, so
    the decision reduces to the project-scoped check reused from the Cameras
    context.
    """
    authorize_project_scope(
        container,
        uow,
        user=user,
        project_id=video.project_id,
        permission=permission,
    )


__all__ = [
    "STATE_VIDEO_CONTAINER",
    "get_video_container",
    "get_video_service",
    "authorize_video",
    "VideoContainerDep",
    "VideoServiceDep",
]
