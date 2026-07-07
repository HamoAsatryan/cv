"""
video_analysis/api/schemas.py
-----------------------------
Request/response schemas for the video-analysis endpoints.

These Pydantic v2 models are the wire representation of the framework-free
:mod:`video_analysis.domain` value objects. Each response schema carries a
``from_domain`` adapter that projects a domain object onto its JSON shape
verbatim; the API mutates or recomputes nothing. The report response reuses the
platform's own response schemas (dashboard, business, recommendations) so the
finished report exposes conversion, heatmap, zones, dwell, business findings and
recommendations exactly as the rest of the platform does.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from api.schemas.business import RuleEvaluationSchema
from api.schemas.dashboard import DashboardSnapshotSchema
from api.schemas.recommendations import RecommendationReportSchema

from video_analysis.domain import (
    UploadedVideo,
    VideoAnalysisReport,
    VideoAnalysisStatus,
    VideoMetadata,
    VideoStatus,
)


class VideoMetadataSchema(BaseModel):
    """Wire representation of a :class:`~video_analysis.domain.VideoMetadata`."""

    model_config = ConfigDict(frozen=True)

    duration_seconds: float
    fps: float
    width: int
    height: int
    frame_count: int
    resolution: str

    @classmethod
    def from_domain(cls, metadata: VideoMetadata) -> "VideoMetadataSchema":
        """Project a domain :class:`VideoMetadata`."""
        return cls(
            duration_seconds=metadata.duration_seconds,
            fps=metadata.fps,
            width=metadata.width,
            height=metadata.height,
            frame_count=metadata.frame_count,
            resolution=metadata.resolution,
        )


class UploadedVideoResponse(BaseModel):
    """The public projection of an :class:`~video_analysis.domain.UploadedVideo`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    project_id: UUID
    camera_id: UUID
    job_id: UUID
    original_filename: str
    stored_filename: str
    metadata: VideoMetadataSchema
    status: VideoStatus
    progress: float
    frames_processed: int
    events_published: int
    event_source: str
    last_error: str | None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    @classmethod
    def from_domain(cls, video: UploadedVideo) -> "UploadedVideoResponse":
        """Project a domain :class:`UploadedVideo`."""
        return cls(
            id=video.video_id,
            project_id=video.project_id,
            camera_id=video.camera_id,
            job_id=video.job_id,
            original_filename=video.original_filename,
            stored_filename=video.stored_filename,
            metadata=VideoMetadataSchema.from_domain(video.metadata),
            status=video.status,
            progress=video.progress,
            frames_processed=video.frames_processed,
            events_published=video.events_published,
            event_source=video.event_source,
            last_error=video.last_error,
            created_at=video.created_at,
            updated_at=video.updated_at,
            started_at=video.started_at,
            completed_at=video.completed_at,
        )


class VideoAnalysisStatusResponse(BaseModel):
    """
    The public projection of a
    :class:`~video_analysis.domain.VideoAnalysisStatus`.

    Fuses the persisted video record with the engine's live run: ``is_live`` is
    ``True`` while a run is executing, and the counters/progress reflect the
    latest observed values.
    """

    model_config = ConfigDict(frozen=True)

    video: UploadedVideoResponse
    is_live: bool
    frames_processed: int
    events_published: int
    progress: float

    @classmethod
    def from_domain(
        cls, status: VideoAnalysisStatus
    ) -> "VideoAnalysisStatusResponse":
        """Project a service :class:`VideoAnalysisStatus`."""
        return cls(
            video=UploadedVideoResponse.from_domain(status.video),
            is_live=status.is_live,
            frames_processed=status.frames_processed,
            events_published=status.events_published,
            progress=status.progress,
        )


class RuntimeStatisticsSchema(BaseModel):
    """
    Runtime statistics for a completed (or in-flight) analysis run.

    Derived entirely from the video record — the number of frames the pipeline
    pulled, the number of events it published, the fractional progress, and the
    probed source metadata.
    """

    model_config = ConfigDict(frozen=True)

    status: VideoStatus
    progress: float
    frames_processed: int
    events_published: int
    frame_count: int
    duration_seconds: float
    fps: float
    started_at: datetime | None
    completed_at: datetime | None

    @classmethod
    def from_domain(cls, video: UploadedVideo) -> "RuntimeStatisticsSchema":
        """Project runtime statistics from a domain :class:`UploadedVideo`."""
        return cls(
            status=video.status,
            progress=video.progress,
            frames_processed=video.frames_processed,
            events_published=video.events_published,
            frame_count=video.metadata.frame_count,
            duration_seconds=video.metadata.duration_seconds,
            fps=video.metadata.fps,
            started_at=video.started_at,
            completed_at=video.completed_at,
        )


class VideoAnalysisReportResponse(BaseModel):
    """
    The public projection of a
    :class:`~video_analysis.domain.VideoAnalysisReport`.

    Bundles the uploaded video, its runtime statistics, and the already-computed
    subsystem outputs — the Dashboard snapshot (which itself carries conversion,
    heatmap, dwell-time and zone reports), the Business rule evaluation, and the
    Recommendation report. Any subsystem disabled in the platform composition is
    projected as ``null``.
    """

    model_config = ConfigDict(frozen=True)

    video: UploadedVideoResponse
    runtime: RuntimeStatisticsSchema
    dashboard: DashboardSnapshotSchema | None
    business: RuleEvaluationSchema | None
    recommendations: RecommendationReportSchema | None

    @classmethod
    def from_domain(
        cls, report: VideoAnalysisReport
    ) -> "VideoAnalysisReportResponse":
        """Project a service :class:`VideoAnalysisReport`."""
        return cls(
            video=UploadedVideoResponse.from_domain(report.video),
            runtime=RuntimeStatisticsSchema.from_domain(report.video),
            dashboard=(
                DashboardSnapshotSchema.from_domain(report.snapshot)
                if report.snapshot is not None
                else None
            ),
            business=(
                RuleEvaluationSchema.from_domain(report.evaluation)
                if report.evaluation is not None
                else None
            ),
            recommendations=(
                RecommendationReportSchema.from_domain(report.recommendations)
                if report.recommendations is not None
                else None
            ),
        )


__all__ = [
    "VideoMetadataSchema",
    "UploadedVideoResponse",
    "VideoAnalysisStatusResponse",
    "RuntimeStatisticsSchema",
    "VideoAnalysisReportResponse",
]
