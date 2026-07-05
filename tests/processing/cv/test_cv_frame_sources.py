"""Tests for the OpenCV-backed frame sources and their factory."""

from __future__ import annotations

from uuid import uuid4

import numpy as np
import pytest

from cameras.domain import Camera, CameraSettings, CameraType, Resolution

from processing.cv.errors import FrameSourceError
from processing.cv.frame_sources import (
    OpenCVFrameSource,
    RtspFrameSource,
    UsbFrameSource,
    VideoFileFrameSource,
    build_cv_frame_source,
)
from processing.domain import ProcessingProfile
from tests.processing.cv.conftest import FakeCapture


def _camera(camera_type: CameraType, stream_url: str, *, fps: int = 25) -> Camera:
    return Camera(
        camera_id=uuid4(),
        project_id=uuid4(),
        name="Cam",
        stream_url=stream_url,
        type=camera_type,
        settings=CameraSettings(resolution=Resolution(1280, 720), fps=fps),
    )


def _frames(count: int) -> list[np.ndarray]:
    return [np.zeros((4, 4, 3), dtype=np.uint8) for _ in range(count)]


def test_read_loop_yields_frames_then_end_of_stream() -> None:
    capture = FakeCapture(_frames(2), width=1280, height=720)
    source = OpenCVFrameSource(target="x", descriptor="fake", capture=capture)
    source.open()

    first = source.read()
    assert first is not None
    assert first.index == 0
    assert first.width == 1280 and first.height == 720
    assert first.data is not None

    second = source.read()
    assert second is not None and second.index == 1
    assert source.read() is None  # exhausted

    source.close()
    assert capture.released is True


def test_max_frames_bounds_a_finite_source() -> None:
    capture = FakeCapture(_frames(5))
    source = OpenCVFrameSource(
        target="x", descriptor="fake", capture=capture, max_frames=2
    )
    source.open()
    assert source.read() is not None
    assert source.read() is not None
    assert source.read() is None


def test_reading_before_open_raises() -> None:
    source = OpenCVFrameSource(target="x", descriptor="fake")
    with pytest.raises(FrameSourceError):
        source.read()


def test_open_failure_raises_frame_source_error() -> None:
    capture = FakeCapture(_frames(1), opened=False)
    source = OpenCVFrameSource(target="x", descriptor="closed", capture=capture)
    with pytest.raises(FrameSourceError):
        source.open()


def test_factory_selects_class_and_target_per_camera_type() -> None:
    profile = ProcessingProfile.realtime()

    rtsp = build_cv_frame_source(
        _camera(CameraType.RTSP, "rtsp://cam/stream"), profile, capture=FakeCapture([])
    )
    usb = build_cv_frame_source(
        _camera(CameraType.USB, "0"), profile, capture=FakeCapture([])
    )
    video = build_cv_frame_source(
        _camera(CameraType.VIDEO_FILE, "clip.mp4"), profile, capture=FakeCapture([])
    )

    assert isinstance(rtsp, RtspFrameSource)
    assert isinstance(usb, UsbFrameSource)
    assert isinstance(video, VideoFileFrameSource)
    assert usb._target == 0  # USB device index parsed to int
    assert rtsp.descriptor == "rtsp:rtsp://cam/stream"


def test_factory_continuous_profile_is_unbounded() -> None:
    source = build_cv_frame_source(
        _camera(CameraType.RTSP, "rtsp://cam/stream"),
        ProcessingProfile.realtime(),
        capture=FakeCapture(_frames(3)),
    )
    source.open()
    # Continuous ⇒ no frame budget; all three frames come through.
    assert sum(source.read() is not None for _ in range(3)) == 3
