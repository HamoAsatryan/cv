"""
video_analysis/service.py
-------------------------
The Video Analysis context's application service: the **orchestration-only**
layer that turns an uploaded file into a completed, queryable analysis by reusing
the existing platform end to end.

The service owns *no* computation. It:

* stores an uploaded file and probes its metadata (via ports);
* mints an *in-memory* temporary :class:`~cameras.domain.Camera` of type
  :attr:`~cameras.domain.CameraType.VIDEO_FILE` and a matching in-memory
  :class:`~processing.domain.ProcessingJob`, and hands them to the existing
  :class:`~processing.ports.ProcessingEngine` — the exact same OpenCV → YOLO →
  ByteTrack → CVEventBuilder → EventBus pipeline an RTSP camera runs. The
  temporary camera is never persisted, so it never appears among a project's
  permanent cameras;
* fuses the persisted :class:`~video_analysis.domain.UploadedVideo` record with
  the engine's live :class:`~processing.domain.ProcessingSession` to report
  status and progress, writing back terminal transitions the runtime observes on
  its own;
* assembles a finished report by flushing the persistence bridge and asking the
  :class:`~video_analysis.ports.AnalysisGateway` for one read pass scoped to the
  video's event source — the Storage → Analytics → Business → Recommendation →
  Dashboard pipeline, reused verbatim.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from uuid import UUID, uuid4

from analytics import AnalyticsWindow
from cameras.domain import (
    Camera,
    CameraSettings,
    CameraStatus,
    CameraType,
    Resolution,
)
from event_bus import EventBus
from identity.ports.clock import Clock
from platform_events import VideoAnalysisCompleted
from processing.domain import ProcessingJob, ProcessingState
from processing.ports import ProcessingEngine

from video_analysis.config import VideoAnalysisConfig
from video_analysis.domain import (
    UploadedVideo,
    VideoAnalysisReport,
    VideoAnalysisStatus,
    VideoMetadata,
    VideoStatus,
)
from video_analysis.errors import (
    UnsupportedVideoError,
    VideoNotFoundError,
    VideoStateError,
    VideoStorageError,
)
from video_analysis.ports import (
    AnalysisGateway,
    UploadedVideoRepository,
    VideoFileStore,
    VideoMetadataProbe,
)


logger = logging.getLogger(__name__)


def _extension_of(filename: str) -> str:
    """Return the lower-case extension (incl. dot) of ``filename`` cross-platform."""
    # Handle both separators so a client-supplied Windows path is parsed safely.
    posix = PurePosixPath(filename).suffix
    windows = PureWindowsPath(filename).suffix
    suffix = windows if len(windows) >= len(posix) else posix
    return suffix.lower()


class VideoAnalysisService:
    """Orchestrates the offline analysis of uploaded video files."""

    def __init__(
        self,
        *,
        videos: UploadedVideoRepository,
        store: VideoFileStore,
        probe: VideoMetadataProbe,
        engine: ProcessingEngine,
        gateway: AnalysisGateway,
        clock: Clock,
        config: VideoAnalysisConfig,
        bus: EventBus | None = None,
    ) -> None:
        self._videos = videos
        self._store = store
        self._probe = probe
        self._engine = engine
        self._gateway = gateway
        self._clock = clock
        self._config = config
        self._bus = bus

    # ── Upload / listing / retrieval ─────────────────────────────────────
    def upload(
        self, *, project_id: UUID, original_filename: str, content: bytes
    ) -> UploadedVideo:
        """
        Store an uploaded file, probe its metadata, and persist its record.

        Raises:
            UnsupportedVideoError: The extension is not an accepted container.
            VideoStorageError: The file was empty or could not be written.
        """
        cleaned_name = original_filename.strip()
        if not cleaned_name:
            raise UnsupportedVideoError("original filename must not be empty")
        extension = _extension_of(cleaned_name)
        if extension not in self._config.supported_extensions:
            raise UnsupportedVideoError(
                f"unsupported video type '{extension or cleaned_name}'; "
                f"accepted: {sorted(self._config.supported_extensions)}"
            )
        if not content:
            raise ValueError("uploaded file is empty")

        video_id = uuid4()
        stored_filename = f"{video_id}{extension}"
        path = self._store.save(stored_filename=stored_filename, content=content)
        metadata = self._probe.probe(path)

        now = self._clock.now()
        video = UploadedVideo(
            video_id=video_id,
            project_id=project_id,
            camera_id=uuid4(),
            job_id=uuid4(),
            original_filename=cleaned_name,
            stored_filename=stored_filename,
            path=path,
            metadata=metadata,
            status=VideoStatus.UPLOADED,
            created_at=now,
            updated_at=now,
        )
        self._videos.add(video)
        return video

    def list_videos(self, *, project_id: UUID) -> list[UploadedVideo]:
        """Return every uploaded video in ``project_id`` (oldest first)."""
        return self._videos.list_for_project(project_id)

    def get_video(self, video_id: UUID) -> UploadedVideo:
        """
        Return the uploaded video with ``video_id``.

        Raises:
            VideoNotFoundError: No such video.
        """
        video = self._videos.get(video_id)
        if video is None:
            raise VideoNotFoundError(f"no uploaded video with id {video_id}")
        return video

    def delete_video(self, video_id: UUID) -> None:
        """
        Stop any live run, delete the stored file, and remove the record.

        Raises:
            VideoNotFoundError: No such video.
        """
        video = self.get_video(video_id)
        self._engine.stop(video.job_id)
        self._store.delete(video.path)
        self._videos.remove(video.video_id)

    # ── Lifecycle ────────────────────────────────────────────────────────
    def start(self, video_id: UUID) -> VideoAnalysisStatus:
        """
        Start analysing the video (from a non-processing state).

        Raises:
            VideoNotFoundError: No such video.
            VideoStateError: The video is already processing.
            VideoStorageError: The stored file has gone missing.
        """
        video = self.get_video(video_id)
        if video.status is VideoStatus.PROCESSING:
            raise VideoStateError(
                "video is already processing; cancel or restart it instead"
            )
        return self._launch(video)

    def restart(self, video_id: UUID) -> VideoAnalysisStatus:
        """
        Stop any live run and start a fresh analysis (legal from any state).

        Raises:
            VideoNotFoundError: No such video.
            VideoStorageError: The stored file has gone missing.
        """
        video = self.get_video(video_id)
        return self._launch(video)

    def cancel(self, video_id: UUID) -> VideoAnalysisStatus:
        """
        Cancel an in-flight analysis.

        Raises:
            VideoNotFoundError: No such video.
            VideoStateError: The video is not currently processing.
        """
        video = self.get_video(video_id)
        if video.status is not VideoStatus.PROCESSING:
            raise VideoStateError("only a processing video can be cancelled")
        self._engine.stop(video.job_id)
        now = self._clock.now()
        cancelled = video.mark_cancelled(now=now)
        self._videos.update(cancelled)
        return self._status_of(cancelled)

    def _launch(self, video: UploadedVideo) -> VideoAnalysisStatus:
        """Stop any prior run, reset the record to processing, and start the engine."""
        if not self._store.exists(video.path):
            raise VideoStorageError(
                f"stored video file is missing: {video.path}"
            )
        self._engine.stop(video.job_id)
        now = self._clock.now()
        started = video.start(now=now)
        self._videos.update(started)

        camera = self._build_camera(started)
        job = self._build_job(started, now=now)
        self._engine.start(job, camera)
        return self._status_of(started)

    # ── Status / progress ────────────────────────────────────────────────
    def status(self, video_id: UUID) -> VideoAnalysisStatus:
        """
        Return the fused status of a video, syncing any terminal transition.

        Raises:
            VideoNotFoundError: No such video.
        """
        video = self.get_video(video_id)
        return self._status_of(video)

    def _status_of(self, video: UploadedVideo) -> VideoAnalysisStatus:
        session = self._engine.status(video.job_id)
        if session is None:
            return VideoAnalysisStatus(
                video=video,
                is_live=False,
                frames_processed=video.frames_processed,
                events_published=video.events_published,
                progress=video.progress,
            )

        now = self._clock.now()
        if video.status is VideoStatus.PROCESSING:
            if session.state is ProcessingState.COMPLETED:
                video = video.mark_completed(
                    frames_processed=session.frames_processed,
                    events_published=session.events_published,
                    now=now,
                )
                self._videos.update(video)
                self._engine.stop(video.job_id)
                self._publish_completed(video)
                return self._resting_status(video)
            if session.state is ProcessingState.ERROR:
                video = video.mark_failed(
                    session.last_error or "processing failed", now=now
                )
                self._videos.update(video)
                self._engine.stop(video.job_id)
                return self._resting_status(video)
            # Still live: refresh the persisted counters if they advanced.
            video = video.with_progress(
                frames_processed=session.frames_processed,
                events_published=session.events_published,
                now=now,
            )
            self._videos.update(video)

        return VideoAnalysisStatus(
            video=video,
            is_live=session.state.is_active,
            frames_processed=max(video.frames_processed, session.frames_processed),
            events_published=max(
                video.events_published, session.events_published
            ),
            progress=self._progress_of(video, session.frames_processed),
        )

    def _resting_status(self, video: UploadedVideo) -> VideoAnalysisStatus:
        return VideoAnalysisStatus(
            video=video,
            is_live=False,
            frames_processed=video.frames_processed,
            events_published=video.events_published,
            progress=video.progress,
        )

    def _publish_completed(self, video: UploadedVideo) -> None:
        """
        Announce a successfully-finished analysis on the shared bus (best-effort).

        Emits a :class:`~platform_events.VideoAnalysisCompleted` carrying only
        primitive fields, so the notification platform reacts off the bus with no
        polling. Publication never changes the analysis behaviour: a missing bus
        is skipped and the bus isolates subscriber failures.
        """
        bus = self._bus
        if bus is None:
            return
        try:
            bus.publish(
                VideoAnalysisCompleted(
                    video_id=str(video.video_id),
                    project_id=str(video.project_id),
                    original_filename=video.original_filename,
                    status=video.status.value,
                    frames_processed=video.frames_processed,
                    events_published=video.events_published,
                    source="video_analysis",
                )
            )
        except Exception:  # noqa: BLE001 - publication must not break analysis
            logger.exception("failed to publish video-analysis-completed event")

    @staticmethod
    def _progress_of(video: UploadedVideo, live_frames: int) -> float:
        if video.status is VideoStatus.COMPLETED:
            return 1.0
        frames = max(video.frames_processed, live_frames)
        total = video.metadata.frame_count
        if total > 0:
            return min(1.0, frames / total)
        return 0.0

    # ── Report ───────────────────────────────────────────────────────────
    def report(self, video_id: UUID) -> VideoAnalysisReport:
        """
        Assemble the finished analysis report for a video.

        Syncs status first (so a run that finished on its own is reflected),
        flushes the persistence bridge so every published event is queryable,
        then asks the analysis gateway for one read pass scoped to this video's
        event source and bundles the subsystems' own value objects verbatim.

        Raises:
            VideoNotFoundError: No such video.
        """
        status = self.status(video_id)
        video = status.video
        self._gateway.flush()
        window = AnalyticsWindow.all_time(sources=(video.event_source,))
        analysis = self._gateway.analyze(window)
        return VideoAnalysisReport(
            video=video,
            snapshot=analysis.snapshot,
            evaluation=analysis.evaluation,
            recommendations=analysis.report,
        )

    # ── In-memory temporary camera / job construction ────────────────────
    def _build_camera(self, video: UploadedVideo) -> Camera:
        """Mint the transient VIDEO_FILE camera the engine opens (never persisted)."""
        return Camera(
            camera_id=video.camera_id,
            project_id=video.project_id,
            name=f"video-analysis:{video.video_id}",
            stream_url=video.path,
            type=CameraType.VIDEO_FILE,
            status=CameraStatus.RUNNING,
            settings=self._camera_settings(video.metadata),
            last_started_at=video.started_at,
            created_at=video.created_at,
            updated_at=video.updated_at,
        )

    @staticmethod
    def _camera_settings(metadata: VideoMetadata) -> CameraSettings:
        fps = int(metadata.fps) if metadata.fps >= 1 else 25
        width = metadata.width if metadata.width > 0 else 1920
        height = metadata.height if metadata.height > 0 else 1080
        return CameraSettings(resolution=Resolution(width, height), fps=fps)

    def _build_job(self, video: UploadedVideo, *, now: datetime) -> ProcessingJob:
        """Mint the transient processing job the engine runs (never persisted)."""
        return ProcessingJob(
            job_id=video.job_id,
            camera_id=video.camera_id,
            project_id=video.project_id,
            name=f"video-analysis:{video.video_id}",
            profile=self._config.offline_profile(),
            state=ProcessingState.RUNNING,
            last_started_at=now,
            created_at=video.created_at,
            updated_at=now,
        )


__all__ = ["VideoAnalysisService"]
