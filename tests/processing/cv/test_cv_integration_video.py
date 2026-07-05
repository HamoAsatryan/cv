"""
Real-OpenCV integration & performance tests.

These exercise the genuine ``cv2.VideoCapture`` path (no fake capture) by writing
a tiny video file and decoding it back through :class:`VideoFileFrameSource` and
:class:`OpenCVFrameDecoder`, and measure framework/decoder throughput with the
:mod:`processing.cv.benchmark` harness. Skipped automatically where OpenCV is
absent.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from cameras.domain import Camera, CameraSettings, CameraType, Resolution

from processing.cv.benchmark import SyntheticFrameSource, benchmark_pipeline
from processing.cv.config import CVPipelineConfig
from processing.cv.decoder import OpenCVFrameDecoder
from processing.cv.frame_sources import build_cv_frame_source
from processing.cv.pipeline import build_cv_pipeline
from processing.domain import ProcessingProfile
from tests.processing.cv.conftest import ListDetector, PassthroughTracker

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")

_FRAME_COUNT = 15
_WIDTH = 64
_HEIGHT = 48


@pytest.fixture
def sample_video(tmp_path: Path) -> Path:
    """Write a short MJPG/AVI clip and return its path (skip if unwritable)."""
    path = tmp_path / "clip.avi"
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(str(path), fourcc, 25.0, (_WIDTH, _HEIGHT))
    if not writer.isOpened():
        writer.release()
        pytest.skip("no MJPG/AVI writer available in this OpenCV build")
    try:
        for _ in range(_FRAME_COUNT):
            writer.write(np.zeros((_HEIGHT, _WIDTH, 3), dtype=np.uint8))
    finally:
        writer.release()
    return path


def _video_camera(path: Path) -> Camera:
    return Camera(
        camera_id=uuid4(),
        project_id=uuid4(),
        name="Clip",
        stream_url=str(path),
        type=CameraType.VIDEO_FILE,
        settings=CameraSettings(resolution=Resolution(_WIDTH, _HEIGHT), fps=25),
    )


def test_video_file_source_decodes_real_frames(sample_video: Path) -> None:
    source = build_cv_frame_source(
        _video_camera(sample_video), ProcessingProfile.offline_batch()
    )
    decoder = OpenCVFrameDecoder()
    source.open()
    try:
        read = 0
        while True:
            frame = source.read()
            if frame is None:
                break
            decoded = decoder.process(frame)
            assert decoded.data is not None
            assert decoded.width > 0 and decoded.height > 0
            read += 1
    finally:
        source.close()

    assert read >= 1  # at least some frames decoded through the real backend


def test_pipeline_throughput_is_realtime_capable() -> None:
    # Framework + decoder overhead only (deterministic stand-in stages), so this
    # asserts the pipeline plumbing is comfortably real-time on CPU.
    source = SyntheticFrameSource(frames=200, width=_WIDTH, height=_HEIGHT)
    pipeline = build_cv_pipeline(
        source="camera:x",
        config=CVPipelineConfig(),
        detector=ListDetector(lambda _: []),
        tracker=PassthroughTracker(),
    )
    result = benchmark_pipeline(source=source, pipeline=pipeline, warmup_frames=5)
    assert result.frames == 195  # 200 emitted − 5 warmup frames (excluded)
    assert result.fps > 100.0
