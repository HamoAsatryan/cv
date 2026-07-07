"""
tests/video_analysis/test_video_processing_opencv.py
----------------------------------------------------
A real-video integration test that drives the Video Analysis service through the
**real OpenCV frame source** (``cv2.VideoCapture``) over a genuine video file
written on the fly, without requiring any YOLO weights.

It wires the real :class:`~processing.engine.LocalProcessingEngine` with the real
:func:`~processing.cv.frame_sources.build_cv_frame_source` (OpenCV decode) and the
deterministic placeholder detection pipeline in place of YOLO/ByteTrack — the
exact seam the platform exposes for a real detector. This proves the offline
run opens and decodes a real container end to end and publishes events through
the EventBus, reusing the existing pipeline rather than duplicating it.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

# Skip cleanly unless the real OpenCV / NumPy stack is installed.
_HAS_CV2 = importlib.util.find_spec("cv2") is not None
_HAS_NUMPY = importlib.util.find_spec("numpy") is not None
pytestmark = pytest.mark.skipif(
    not (_HAS_CV2 and _HAS_NUMPY),
    reason="requires the real OpenCV/NumPy stack for real video decoding",
)

from event import Event  # noqa: E402
from local_event_bus import LocalEventBus  # noqa: E402
from processing.cv.frame_sources import build_cv_frame_source  # noqa: E402
from processing.engine import LocalProcessingEngine  # noqa: E402

from video_analysis.config import VideoAnalysisConfig  # noqa: E402
from video_analysis.domain import VideoStatus  # noqa: E402
from video_analysis.probe import OpenCVVideoProbe  # noqa: E402
from video_analysis.service import VideoAnalysisService  # noqa: E402
from video_analysis.storage import FilesystemVideoStore  # noqa: E402

from tests.identity.conftest import FakeClock  # noqa: E402
from tests.video_analysis.conftest import (  # noqa: E402
    FakeAnalysisGateway,
    InMemoryUploadedVideoRepository,
    wait_until,
)
from uuid import uuid4  # noqa: E402


def _write_video(path: Path, *, frames: int = 12, size: int = 64) -> bool:
    """
    Write a real video file at ``path`` with ``frames`` solid-colour frames.

    Returns whether a usable encoder was found (``cv2.VideoWriter`` opened); when
    no codec is available the test is skipped rather than failing.
    """
    import cv2
    import numpy as np

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, 10.0, (size, size))
    if not writer.isOpened():
        return False
    try:
        for i in range(frames):
            frame = np.full((size, size, 3), (i * 7) % 256, dtype=np.uint8)
            writer.write(frame)
    finally:
        writer.release()
    return path.is_file() and path.stat().st_size > 0


def test_real_mp4_runs_through_opencv_pipeline(tmp_path: Path) -> None:
    video_path = tmp_path / "clip.mp4"
    if not _write_video(video_path):
        pytest.skip("no OpenCV video encoder available in this environment")

    clock = FakeClock()
    bus = LocalEventBus()
    published: list[Event] = []
    bus.subscribe(Event, published.append)

    # The real OpenCV frame source + the placeholder detector (no YOLO weights).
    engine = LocalProcessingEngine(
        bus=bus, clock=clock, source_factory=build_cv_frame_source
    )
    service = VideoAnalysisService(
        videos=InMemoryUploadedVideoRepository(),
        store=FilesystemVideoStore(tmp_path / "store"),
        probe=OpenCVVideoProbe(),
        engine=engine,
        gateway=FakeAnalysisGateway(),
        clock=clock,
        config=VideoAnalysisConfig(max_frames=100),
    )
    try:
        video = service.upload(
            project_id=uuid4(),
            original_filename="clip.mp4",
            content=video_path.read_bytes(),
        )
        # OpenCV probed the real container's metadata on upload.
        assert video.metadata.frame_count >= 1
        assert video.metadata.width > 0 and video.metadata.height > 0

        service.start(video.video_id)

        def _done() -> bool:
            return (
                service.status(video.video_id).video.status
                is VideoStatus.COMPLETED
            )

        assert wait_until(_done, timeout=10.0), "real OpenCV run did not complete"

        status = service.status(video.video_id)
        assert status.frames_processed >= 1
        assert status.events_published >= 1
        # Events were published through the real EventBus, stamped with the
        # temporary camera's source.
        assert published
        assert all(e.source == video.event_source for e in published)
    finally:
        engine.close()
