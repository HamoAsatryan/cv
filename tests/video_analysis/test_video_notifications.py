"""
tests/video_analysis/test_video_notifications.py
------------------------------------------------
Integration test for the Video Analysis context's Phase-3 event emission.

When an offline analysis finishes successfully, the service publishes a
:class:`~platform_events.VideoAnalysisCompleted` event onto the shared event bus
(the same bus the processing engine and the Notification Platform use), carrying
only primitive fields. This proves the additive publication without changing the
existing analysis behaviour: the terminal transition is still detected and
persisted exactly as before.
"""

from __future__ import annotations

from local_event_bus import LocalEventBus
from processing.domain import ProcessingState
from video_analysis.config import VideoAnalysisConfig
from video_analysis.domain import UploadedVideo, VideoMetadata, VideoStatus
from video_analysis.ports import VideoFileStore, VideoMetadataProbe
from video_analysis.service import VideoAnalysisService
from platform_events import VideoAnalysisCompleted

from tests.identity.conftest import FakeClock
from tests.video_analysis.conftest import (
    FakeAnalysisGateway,
    FakeProcessingEngine,
    InMemoryUploadedVideoRepository,
    make_session,
    make_uploaded_video,
)


class _UnusedStore(VideoFileStore):
    """A store stub: the status/completion path never touches storage."""

    def save(self, *, stored_filename: str, content: bytes) -> str:  # pragma: no cover
        raise NotImplementedError

    def delete(self, path: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def exists(self, path: str) -> bool:  # pragma: no cover
        return True


class _UnusedProbe(VideoMetadataProbe):
    """A probe stub: the status/completion path never probes a file."""

    def probe(self, path: str) -> VideoMetadata:  # pragma: no cover
        return VideoMetadata()


def _build_service(
    *, bus: LocalEventBus, repo: InMemoryUploadedVideoRepository, engine: FakeProcessingEngine
) -> VideoAnalysisService:
    return VideoAnalysisService(
        videos=repo,
        store=_UnusedStore(),
        probe=_UnusedProbe(),
        engine=engine,
        gateway=FakeAnalysisGateway(),
        clock=FakeClock(),
        config=VideoAnalysisConfig(),
        bus=bus,
    )


def test_completion_publishes_video_analysis_completed() -> None:
    """A run reaching COMPLETED publishes a ``VideoAnalysisCompleted`` event."""
    bus = LocalEventBus()
    captured: list[VideoAnalysisCompleted] = []
    bus.subscribe(VideoAnalysisCompleted, captured.append)

    repo = InMemoryUploadedVideoRepository()
    engine = FakeProcessingEngine()
    service = _build_service(bus=bus, repo=repo, engine=engine)

    video: UploadedVideo = make_uploaded_video(
        original_filename="store-clip.mp4",
        status=VideoStatus.PROCESSING,
        started_at=FakeClock().now(),
    )
    repo.add(video)
    # Script the engine so the next status read observes a finished run.
    engine.set_session(
        video.job_id,
        make_session(
            video.job_id, state=ProcessingState.COMPLETED, frames=5, events=3
        ),
    )

    status = service.status(video.video_id)

    assert status.video.status is VideoStatus.COMPLETED
    assert len(captured) == 1
    event = captured[0]
    assert event.video_id == str(video.video_id)
    assert event.project_id == str(video.project_id)
    assert event.original_filename == "store-clip.mp4"
    assert event.status == "completed"
    assert event.frames_processed == 5
    assert event.events_published == 3


def test_completion_without_bus_stays_silent() -> None:
    """With no bus wired, completion still works and publishes nothing."""
    repo = InMemoryUploadedVideoRepository()
    engine = FakeProcessingEngine()
    service = VideoAnalysisService(
        videos=repo,
        store=_UnusedStore(),
        probe=_UnusedProbe(),
        engine=engine,
        gateway=FakeAnalysisGateway(),
        clock=FakeClock(),
        config=VideoAnalysisConfig(),
    )
    video = make_uploaded_video(
        status=VideoStatus.PROCESSING, started_at=FakeClock().now()
    )
    repo.add(video)
    engine.set_session(
        video.job_id, make_session(video.job_id, state=ProcessingState.COMPLETED)
    )

    # No bus was injected: the terminal transition is still applied normally.
    status = service.status(video.video_id)
    assert status.video.status is VideoStatus.COMPLETED
