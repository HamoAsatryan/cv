"""
tests/video_analysis/test_video_service.py
------------------------------------------
Integration tests for the :class:`~video_analysis.service.VideoAnalysisService`
orchestration, wiring the real filesystem store and OpenCV probe with an
in-memory repository and a controllable fake processing engine / analysis
gateway. These exercise the upload → start → status → report lifecycle
deterministically, without threads.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cameras.domain import CameraType
from processing.domain import ProcessingState

from video_analysis.config import VideoAnalysisConfig
from video_analysis.domain import VideoStatus
from video_analysis.errors import (
    UnsupportedVideoError,
    VideoNotFoundError,
    VideoStateError,
    VideoStorageError,
)
from video_analysis.probe import OpenCVVideoProbe
from video_analysis.service import VideoAnalysisService
from video_analysis.storage import FilesystemVideoStore

from tests.identity.conftest import FakeClock
from tests.video_analysis.conftest import (
    FakeAnalysisGateway,
    FakeProcessingEngine,
    InMemoryUploadedVideoRepository,
    make_session,
)
from uuid import uuid4


@pytest.fixture
def service(
    tmp_path: Path,
    clock: FakeClock,
    videos_repo: InMemoryUploadedVideoRepository,
    fake_engine: FakeProcessingEngine,
    fake_gateway: FakeAnalysisGateway,
    video_config: VideoAnalysisConfig,
) -> VideoAnalysisService:
    store = FilesystemVideoStore(tmp_path / "videos")
    return VideoAnalysisService(
        videos=videos_repo,
        store=store,
        probe=OpenCVVideoProbe(),
        engine=fake_engine,
        gateway=fake_gateway,
        clock=clock,
        config=video_config,
    )


def test_upload_persists_record_and_file(service: VideoAnalysisService) -> None:
    project_id = uuid4()
    video = service.upload(
        project_id=project_id,
        original_filename="Front Door.MP4",
        content=b"some-bytes",
    )
    assert video.project_id == project_id
    assert video.status is VideoStatus.UPLOADED
    assert video.stored_filename.endswith(".mp4")
    assert Path(video.path).is_file()
    # Listed for its project.
    listed = service.list_videos(project_id=project_id)
    assert [v.video_id for v in listed] == [video.video_id]


def test_upload_rejects_unsupported_extension(service: VideoAnalysisService) -> None:
    with pytest.raises(UnsupportedVideoError):
        service.upload(
            project_id=uuid4(), original_filename="notes.txt", content=b"x"
        )


def test_upload_rejects_empty_file(service: VideoAnalysisService) -> None:
    with pytest.raises(ValueError):
        service.upload(
            project_id=uuid4(), original_filename="clip.mp4", content=b""
        )


def test_get_missing_raises(service: VideoAnalysisService) -> None:
    with pytest.raises(VideoNotFoundError):
        service.get_video(uuid4())


def test_start_launches_temporary_video_file_camera(
    service: VideoAnalysisService, fake_engine: FakeProcessingEngine
) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    status = service.start(video.video_id)

    assert status.video.status is VideoStatus.PROCESSING
    assert status.is_live is True
    assert len(fake_engine.started) == 1
    job, camera = fake_engine.started[0]
    # The temporary camera is a VIDEO_FILE camera pointing at the stored path.
    assert camera.type is CameraType.VIDEO_FILE
    assert camera.stream_url == video.path
    assert camera.camera_id == video.camera_id
    # The reused offline profile carries the configured frame ceiling.
    assert job.profile.continuous is False
    assert job.profile.metadata["max_frames"] == service._config.max_frames


def test_start_twice_conflicts(service: VideoAnalysisService) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    service.start(video.video_id)
    with pytest.raises(VideoStateError):
        service.start(video.video_id)


def test_start_missing_file_raises(
    service: VideoAnalysisService, tmp_path: Path
) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    Path(video.path).unlink()
    with pytest.raises(VideoStorageError):
        service.start(video.video_id)


def test_status_completes_when_engine_finishes(
    service: VideoAnalysisService, fake_engine: FakeProcessingEngine
) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    service.start(video.video_id)
    fake_engine.set_session(
        video.job_id,
        make_session(
            video.job_id, state=ProcessingState.COMPLETED, frames=42, events=42
        ),
    )
    status = service.status(video.video_id)
    assert status.video.status is VideoStatus.COMPLETED
    assert status.is_live is False
    assert status.frames_processed == 42
    assert status.progress == 1.0
    # The finished run is released from the engine.
    assert video.job_id in fake_engine.stopped


def test_status_fails_when_engine_errors(
    service: VideoAnalysisService, fake_engine: FakeProcessingEngine
) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    service.start(video.video_id)
    fake_engine.set_session(
        video.job_id,
        make_session(
            video.job_id, state=ProcessingState.ERROR, error="decoder blew up"
        ),
    )
    status = service.status(video.video_id)
    assert status.video.status is VideoStatus.FAILED
    assert status.video.last_error == "decoder blew up"


def test_cancel_only_when_processing(
    service: VideoAnalysisService, fake_engine: FakeProcessingEngine
) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    with pytest.raises(VideoStateError):
        service.cancel(video.video_id)

    service.start(video.video_id)
    status = service.cancel(video.video_id)
    assert status.video.status is VideoStatus.CANCELLED
    assert video.job_id in fake_engine.stopped


def test_restart_from_terminal_state(
    service: VideoAnalysisService, fake_engine: FakeProcessingEngine
) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    service.start(video.video_id)
    service.cancel(video.video_id)
    status = service.restart(video.video_id)
    assert status.video.status is VideoStatus.PROCESSING
    assert len(fake_engine.started) == 2


def test_delete_stops_run_and_removes_file(
    service: VideoAnalysisService, fake_engine: FakeProcessingEngine
) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    path = Path(video.path)
    assert path.is_file()
    service.delete_video(video.video_id)
    assert not path.is_file()
    assert video.job_id in fake_engine.stopped
    with pytest.raises(VideoNotFoundError):
        service.get_video(video.video_id)


def test_report_flushes_and_scopes_to_event_source(
    service: VideoAnalysisService,
    fake_engine: FakeProcessingEngine,
    fake_gateway: FakeAnalysisGateway,
) -> None:
    video = service.upload(
        project_id=uuid4(), original_filename="clip.mp4", content=b"bytes"
    )
    service.start(video.video_id)
    fake_engine.set_session(
        video.job_id,
        make_session(
            video.job_id, state=ProcessingState.COMPLETED, frames=5, events=5
        ),
    )
    report = service.report(video.video_id)

    assert report.video.status is VideoStatus.COMPLETED
    assert fake_gateway.flush_calls == 1
    assert fake_gateway.windows[-1].sources == (video.event_source,)
    # An empty analysis projects each subsystem output as None.
    assert report.snapshot is None
    assert report.evaluation is None
    assert report.recommendations is None
