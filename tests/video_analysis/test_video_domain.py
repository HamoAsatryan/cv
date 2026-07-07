"""
tests/video_analysis/test_video_domain.py
-----------------------------------------
Unit tests for the framework-free Video Analysis domain: the
:class:`~video_analysis.domain.UploadedVideo` aggregate, its
:class:`~video_analysis.domain.VideoMetadata` value object, and the
:class:`~video_analysis.domain.VideoStatus` lifecycle.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from video_analysis.domain import VideoMetadata, VideoStatus

from tests.video_analysis.conftest import make_uploaded_video

NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)


def test_metadata_resolution_and_roundtrip() -> None:
    metadata = VideoMetadata(
        duration_seconds=12.0, fps=25.0, width=1920, height=1080, frame_count=300
    )
    assert metadata.resolution == "1920x1080"
    assert VideoMetadata.from_dict(metadata.to_dict()) == metadata


@pytest.mark.parametrize(
    "kwargs",
    [
        {"duration_seconds": -1.0},
        {"fps": -1.0},
        {"width": -1},
        {"frame_count": -1},
    ],
)
def test_metadata_rejects_negative(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        VideoMetadata(**kwargs)


def test_uploaded_video_requires_non_empty_fields() -> None:
    with pytest.raises(ValueError):
        make_uploaded_video(original_filename="   ")
    with pytest.raises(ValueError):
        make_uploaded_video(path="")


def test_event_source_is_camera_scoped() -> None:
    video = make_uploaded_video()
    assert video.event_source == f"camera:{video.camera_id}"


def test_progress_uses_frame_count() -> None:
    video = make_uploaded_video(
        metadata=VideoMetadata(frame_count=100), frames_processed=25
    )
    assert video.progress == pytest.approx(0.25)


def test_progress_completed_without_frame_count_is_full() -> None:
    video = make_uploaded_video(status=VideoStatus.COMPLETED)
    assert video.progress == 1.0


def test_lifecycle_transitions() -> None:
    video = make_uploaded_video(
        metadata=VideoMetadata(frame_count=10),
        frames_processed=3,
        events_published=2,
    )

    started = video.start(now=NOW)
    assert started.status is VideoStatus.PROCESSING
    assert started.frames_processed == 0
    assert started.events_published == 0
    assert started.started_at == NOW

    progressed = started.with_progress(
        frames_processed=4, events_published=4, now=NOW
    )
    assert progressed.frames_processed == 4

    # Counters are monotonic: a stale lower reading never lowers them.
    stale = progressed.with_progress(
        frames_processed=1, events_published=1, now=NOW
    )
    assert stale.frames_processed == 4

    completed = progressed.mark_completed(
        frames_processed=10, events_published=10, now=NOW
    )
    assert completed.status is VideoStatus.COMPLETED
    assert completed.completed_at == NOW
    assert completed.progress == 1.0


def test_mark_failed_and_cancelled() -> None:
    video = make_uploaded_video().start(now=NOW)
    failed = video.mark_failed("boom", now=NOW)
    assert failed.status is VideoStatus.FAILED
    assert failed.last_error == "boom"

    cancelled = video.mark_cancelled(now=NOW)
    assert cancelled.status is VideoStatus.CANCELLED


def test_status_flags() -> None:
    assert VideoStatus.PROCESSING.is_active
    assert not VideoStatus.COMPLETED.is_active
    assert VideoStatus.COMPLETED.is_terminal
    assert not VideoStatus.PROCESSING.is_terminal


def test_uploaded_video_is_frozen() -> None:
    video = make_uploaded_video()
    with pytest.raises(AttributeError):
        video.status = VideoStatus.COMPLETED  # type: ignore[misc]
