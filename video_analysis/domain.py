"""
video_analysis/domain.py
------------------------
The Video Analysis context's framework-free domain: the :class:`UploadedVideo`
aggregate, its :class:`VideoMetadata` value object, the :class:`VideoStatus`
lifecycle enumeration, and the read-model value objects the service returns
(:class:`VideoAnalysisStatus`, :class:`VideoAnalysisReport`).

An :class:`UploadedVideo` is the *persisted record* of one uploaded file and the
temporary camera/job identities used to process it. Like the Camera and
ProcessingJob aggregates it mirrors, it is a frozen dataclass whose lifecycle
methods return **new** instances (never mutating in place), so the domain stays
pure, deterministic, and trivially unit-testable — no filesystem, no framework,
no I/O.

The record deliberately carries the :attr:`~UploadedVideo.camera_id` and
:attr:`~UploadedVideo.job_id` of the *temporary* camera and processing run used
to analyse the file. That camera never exists in the permanent cameras table —
it is materialised in memory only for the duration of a run — but its stable
:attr:`~UploadedVideo.event_source` lets the finished report be scoped to
exactly this video's events without a schema change.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Optional
from uuid import UUID

if TYPE_CHECKING:
    from dashboard import DashboardSnapshot
    from business import RuleEvaluation
    from recommendation import RecommendationReport

__all__ = [
    "VideoStatus",
    "VideoMetadata",
    "UploadedVideo",
    "VideoAnalysisStatus",
    "VideoAnalysisReport",
]


class VideoStatus(str, Enum):
    """
    The lifecycle state of an uploaded video's analysis.

    The lifecycle is a small, explicit state machine::

        UPLOADED ──start──▶ PROCESSING ──(source exhausted)──▶ COMPLETED
           ▲                    │  │
           │        cancel      │  └────────── fault ─────────▶ FAILED
           │                    ▼
           └──── restart ──── CANCELLED
                    (restart is legal from any terminal state → PROCESSING)

    * ``UPLOADED`` — stored, probed, never analysed.
    * ``PROCESSING`` — a processing run is live over the file.
    * ``COMPLETED`` — the file was fully processed (source exhausted).
    * ``FAILED`` — a fault was recorded during processing (see ``last_error``).
    * ``CANCELLED`` — analysis was deliberately cancelled.
    """

    UPLOADED = "uploaded"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value

    @property
    def is_active(self) -> bool:
        """Whether a processing run is (or should be) live for this status."""
        return self is VideoStatus.PROCESSING

    @property
    def is_terminal(self) -> bool:
        """Whether the status is a resting (non-processing) state."""
        return self in (
            VideoStatus.UPLOADED,
            VideoStatus.COMPLETED,
            VideoStatus.FAILED,
            VideoStatus.CANCELLED,
        )


@dataclass(frozen=True, slots=True)
class VideoMetadata:
    """
    The technical metadata probed from an uploaded video.

    Attributes:
        duration_seconds: Playback duration in seconds (``0.0`` if unknown).
        fps: Frames per second reported by the container (``0.0`` if unknown).
        width: Frame width in pixels (``0`` if unknown).
        height: Frame height in pixels (``0`` if unknown).
        frame_count: Total number of frames (``0`` if unknown); drives progress.
    """

    duration_seconds: float = 0.0
    fps: float = 0.0
    width: int = 0
    height: int = 0
    frame_count: int = 0

    def __post_init__(self) -> None:
        if self.duration_seconds < 0:
            raise ValueError("duration_seconds must not be negative")
        if self.fps < 0:
            raise ValueError("fps must not be negative")
        if self.width < 0 or self.height < 0:
            raise ValueError("resolution must not be negative")
        if self.frame_count < 0:
            raise ValueError("frame_count must not be negative")

    @property
    def resolution(self) -> str:
        """A human-readable ``WIDTHxHEIGHT`` label."""
        return f"{self.width}x{self.height}"

    def to_dict(self) -> dict[str, Any]:
        """Project onto a JSON-serialisable mapping."""
        return {
            "duration_seconds": self.duration_seconds,
            "fps": self.fps,
            "width": self.width,
            "height": self.height,
            "frame_count": self.frame_count,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VideoMetadata":
        """Rebuild from a mapping produced by :meth:`to_dict`."""
        return cls(
            duration_seconds=float(data.get("duration_seconds", 0.0)),
            fps=float(data.get("fps", 0.0)),
            width=int(data.get("width", 0)),
            height=int(data.get("height", 0)),
            frame_count=int(data.get("frame_count", 0)),
        )


@dataclass(frozen=True, slots=True)
class UploadedVideo:
    """
    The uploaded-video aggregate: one uploaded file and its analysis lifecycle.

    Lifecycle methods return copies rather than mutating, so an uploaded video is
    a value with a well-defined state machine (see :class:`VideoStatus`).

    Attributes:
        video_id: Stable unique identity (UUID).
        project_id: The owning project's id.
        camera_id: The id of the *temporary* video-file camera used to process
            this file. That camera lives in memory only for the duration of a
            run and never appears among the project's permanent cameras.
        job_id: The id of the temporary processing run for this file.
        original_filename: The client-supplied filename (preserved for display).
        stored_filename: The UUID-based filename the file is stored under.
        path: The absolute path the file is stored at.
        metadata: The probed :class:`VideoMetadata`.
        status: The current :class:`VideoStatus`.
        frames_processed: Frames processed by the (last) run so far.
        events_published: Events published by the (last) run so far.
        last_error: The most recent error message, if any.
        created_at: UTC upload timestamp.
        updated_at: UTC timestamp of the last mutation.
        started_at: UTC time analysis last started, if ever.
        completed_at: UTC time analysis last reached a terminal state, if ever.
    """

    video_id: UUID
    project_id: UUID
    camera_id: UUID
    job_id: UUID
    original_filename: str
    stored_filename: str
    path: str
    metadata: VideoMetadata = field(default_factory=VideoMetadata)
    status: VideoStatus = VideoStatus.UPLOADED
    frames_processed: int = 0
    events_published: int = 0
    last_error: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.min)
    updated_at: datetime = field(default_factory=lambda: datetime.min)
    started_at: datetime | None = None
    completed_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.original_filename.strip():
            raise ValueError("original_filename must not be empty")
        if not self.stored_filename.strip():
            raise ValueError("stored_filename must not be empty")
        if not self.path.strip():
            raise ValueError("path must not be empty")

    # ── Derived, pipeline-facing identity ─────────────────────────────────
    @property
    def event_source(self) -> str:
        """
        The stable ``source`` stamped on every event this video's run publishes.

        Mirrors :attr:`cameras.domain.Camera.event_source` so a report can be
        scoped to exactly this video's events via its temporary camera id.
        """
        return f"camera:{self.camera_id}"

    @property
    def progress(self) -> float:
        """
        Fractional processing progress in ``[0.0, 1.0]``.

        Derived from ``frames_processed / metadata.frame_count`` when the frame
        count is known; otherwise ``1.0`` once terminal, else ``0.0``.
        """
        if self.metadata.frame_count > 0:
            return min(1.0, self.frames_processed / self.metadata.frame_count)
        if self.status is VideoStatus.COMPLETED:
            return 1.0
        return 0.0

    # ── Lifecycle transitions ─────────────────────────────────────────────
    def start(self, *, now: datetime) -> "UploadedVideo":
        """Return a copy in the ``PROCESSING`` state, counters reset."""
        return replace(
            self,
            status=VideoStatus.PROCESSING,
            frames_processed=0,
            events_published=0,
            last_error=None,
            started_at=now,
            completed_at=None,
            updated_at=now,
        )

    def with_progress(
        self, *, frames_processed: int, events_published: int, now: datetime
    ) -> "UploadedVideo":
        """Return a copy with refreshed live counters (monotonic, non-negative)."""
        return replace(
            self,
            frames_processed=max(self.frames_processed, frames_processed),
            events_published=max(self.events_published, events_published),
            updated_at=now,
        )

    def mark_completed(
        self,
        *,
        frames_processed: int,
        events_published: int,
        now: datetime,
    ) -> "UploadedVideo":
        """Return a copy in the ``COMPLETED`` state (source exhausted)."""
        return replace(
            self,
            status=VideoStatus.COMPLETED,
            frames_processed=max(self.frames_processed, frames_processed),
            events_published=max(self.events_published, events_published),
            last_error=None,
            completed_at=now,
            updated_at=now,
        )

    def mark_failed(self, message: str, *, now: datetime) -> "UploadedVideo":
        """Return a copy in the ``FAILED`` state carrying ``message``."""
        return replace(
            self,
            status=VideoStatus.FAILED,
            last_error=message,
            completed_at=now,
            updated_at=now,
        )

    def mark_cancelled(self, *, now: datetime) -> "UploadedVideo":
        """Return a copy in the ``CANCELLED`` state."""
        return replace(
            self,
            status=VideoStatus.CANCELLED,
            completed_at=now,
            updated_at=now,
        )


@dataclass(frozen=True, slots=True)
class VideoAnalysisStatus:
    """
    The read-model fusing an uploaded video's record with its live run state.

    Attributes:
        video: The persisted :class:`UploadedVideo` (last known state).
        is_live: Whether a processing run is currently registered in the engine.
        frames_processed: The effective frames processed (live when running,
            else the persisted count).
        events_published: The effective events published.
        progress: Fractional progress in ``[0.0, 1.0]``.
    """

    video: UploadedVideo
    is_live: bool
    frames_processed: int
    events_published: int
    progress: float


@dataclass(frozen=True, slots=True)
class VideoAnalysisReport:
    """
    The finished analysis report for a completed video.

    It bundles the value objects the **already-existing** read-side subsystems
    produce for this video's event window; the Video Analysis layer computes
    none of them — it only orchestrates the calls and scopes them to the video's
    temporary camera source.

    Attributes:
        video: The :class:`UploadedVideo` the report describes.
        snapshot: The Dashboard's aggregated view (conversion, heatmap, zones,
            dwell time), or ``None`` if the dashboard is disabled.
        evaluation: The Business Rule Engine's findings, or ``None``.
        recommendations: The Recommendation Engine's actionable report, or
            ``None``.
    """

    video: UploadedVideo
    snapshot: Optional["DashboardSnapshot"]
    evaluation: Optional["RuleEvaluation"]
    recommendations: Optional["RecommendationReport"]
