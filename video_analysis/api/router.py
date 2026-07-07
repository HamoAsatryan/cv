"""
video_analysis/api/router.py
----------------------------
The uploaded-video endpoints: upload/list/read/delete plus the analysis controls
(start/cancel/restart), a fused status probe, and the finished report.

Every handler is a thin adapter: it authenticates the caller (bearer token),
enforces the relevant ``video:*`` permission within the video's owning project,
delegates to the request-scoped
:class:`~video_analysis.service.VideoAnalysisService`, and projects the result
onto a response schema. No business logic lives here — orchestration is the
service's job and every heavy computation belongs to the reused subsystems.

Authorization inherits the project scope, so an organization admin governs a
project's uploads without an explicit per-project membership. Reading (list, get,
status, report) requires ``video:read``; uploading ``video:upload``; deleting
``video:delete``; and the controls require ``video:start`` / ``video:cancel`` /
``video:restart``.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status

from cameras.api.dependencies import authorize_project_scope
from identity_api.dependencies import ContainerDep, CurrentUser, UowDep

from video_analysis.api.dependencies import (
    VideoServiceDep,
    authorize_video,
)
from video_analysis.api.schemas import (
    UploadedVideoResponse,
    VideoAnalysisReportResponse,
    VideoAnalysisStatusResponse,
)
from video_analysis.permissions import (
    VIDEO_CANCEL,
    VIDEO_DELETE,
    VIDEO_READ,
    VIDEO_RESTART,
    VIDEO_START,
    VIDEO_UPLOAD,
)

router = APIRouter(prefix="/videos", tags=["videos"])


@router.post(
    "",
    response_model=UploadedVideoResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a video",
    description=(
        "Upload a video file (MP4/MOV/AVI) into a project (requires the upload "
        "permission there). The file is stored, its metadata probed, and a "
        "temporary VIDEO_FILE camera reserved for its analysis run."
    ),
)
async def upload_video(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
    project_id: UUID = Form(description="The project to upload into."),
    file: UploadFile = File(description="The video file to upload."),
) -> UploadedVideoResponse:
    """Upload a video file into a project the caller may write to."""
    authorize_project_scope(
        container, uow, user=user, project_id=project_id, permission=VIDEO_UPLOAD
    )
    content = await file.read()
    video = videos.upload(
        project_id=project_id,
        original_filename=file.filename or "upload",
        content=content,
    )
    return UploadedVideoResponse.from_domain(video)


@router.get(
    "",
    response_model=list[UploadedVideoResponse],
    summary="List uploaded videos",
    description=(
        "List a project's uploaded videos (requires video read permission there)."
    ),
)
def list_videos(
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
    project_id: UUID = Query(description="The project whose videos to list."),
) -> list[UploadedVideoResponse]:
    """List the uploaded videos belonging to a project the caller may read."""
    authorize_project_scope(
        container, uow, user=user, project_id=project_id, permission=VIDEO_READ
    )
    return [
        UploadedVideoResponse.from_domain(video)
        for video in videos.list_videos(project_id=project_id)
    ]


@router.get(
    "/{video_id}",
    response_model=UploadedVideoResponse,
    summary="Get an uploaded video",
    description="Fetch one uploaded video (requires read permission).",
)
def get_video(
    video_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
) -> UploadedVideoResponse:
    """Fetch a single uploaded video the caller may read."""
    video = videos.get_video(video_id)
    authorize_video(container, uow, user=user, video=video, permission=VIDEO_READ)
    return UploadedVideoResponse.from_domain(video)


@router.delete(
    "/{video_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an uploaded video",
    description=(
        "Stop any live run, delete the stored file, and remove the record "
        "(requires the delete permission)."
    ),
)
def delete_video(
    video_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
) -> Response:
    """Delete an uploaded video the caller may delete."""
    video = videos.get_video(video_id)
    authorize_video(
        container, uow, user=user, video=video, permission=VIDEO_DELETE
    )
    videos.delete_video(video_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{video_id}/start",
    response_model=VideoAnalysisStatusResponse,
    summary="Start analysing a video",
    description="Start a video's analysis run (requires the start permission).",
)
def start_video(
    video_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
) -> VideoAnalysisStatusResponse:
    """Start analysing an uploaded video."""
    video = videos.get_video(video_id)
    authorize_video(
        container, uow, user=user, video=video, permission=VIDEO_START
    )
    return VideoAnalysisStatusResponse.from_domain(videos.start(video_id))


@router.post(
    "/{video_id}/cancel",
    response_model=VideoAnalysisStatusResponse,
    summary="Cancel a video analysis",
    description="Cancel an in-flight analysis run (requires the cancel permission).",
)
def cancel_video(
    video_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
) -> VideoAnalysisStatusResponse:
    """Cancel a video's in-flight analysis run."""
    video = videos.get_video(video_id)
    authorize_video(
        container, uow, user=user, video=video, permission=VIDEO_CANCEL
    )
    return VideoAnalysisStatusResponse.from_domain(videos.cancel(video_id))


@router.post(
    "/{video_id}/restart",
    response_model=VideoAnalysisStatusResponse,
    summary="Restart a video analysis",
    description=(
        "Stop any live run and start a fresh analysis (requires the restart "
        "permission)."
    ),
)
def restart_video(
    video_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
) -> VideoAnalysisStatusResponse:
    """Restart a video's analysis run."""
    video = videos.get_video(video_id)
    authorize_video(
        container, uow, user=user, video=video, permission=VIDEO_RESTART
    )
    return VideoAnalysisStatusResponse.from_domain(videos.restart(video_id))


@router.get(
    "/{video_id}/status",
    response_model=VideoAnalysisStatusResponse,
    summary="Video analysis status",
    description=(
        "Return the fused status of a video — persisted record and live run "
        "(requires read permission)."
    ),
)
def video_status(
    video_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
) -> VideoAnalysisStatusResponse:
    """Return an uploaded video's fused status."""
    video = videos.get_video(video_id)
    authorize_video(container, uow, user=user, video=video, permission=VIDEO_READ)
    return VideoAnalysisStatusResponse.from_domain(videos.status(video_id))


@router.get(
    "/{video_id}/report",
    response_model=VideoAnalysisReportResponse,
    summary="Video analysis report",
    description=(
        "Return the finished analysis report — the Dashboard snapshot "
        "(conversion, heatmap, dwell, zones), business findings, recommendations "
        "and runtime statistics (requires read permission)."
    ),
)
def video_report(
    video_id: UUID,
    user: CurrentUser,
    uow: UowDep,
    container: ContainerDep,
    videos: VideoServiceDep,
) -> VideoAnalysisReportResponse:
    """Return an uploaded video's finished analysis report."""
    video = videos.get_video(video_id)
    authorize_video(container, uow, user=user, video=video, permission=VIDEO_READ)
    return VideoAnalysisReportResponse.from_domain(videos.report(video_id))


__all__ = ["router"]
