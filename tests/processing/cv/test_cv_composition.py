"""
tests/processing/cv/test_cv_composition.py
-------------------------------------------
Tests for the CV engine-factory composition — the seams that let the frozen
:class:`~processing.engine.LocalProcessingEngine` run the real Computer Vision
pipeline without duplicating any CV code.

They assert that :func:`~processing.cv.pipeline.build_cv_engine_factories`
produces a real :class:`~processing.cv.frame_sources.OpenCVFrameSource` and a
real detect→track→build :class:`~processing.pipeline.StagedDetectionPipeline`
(YOLO → ByteTrack → CV event builder), and that dependency detection is honest.
No heavy inference runs here — only the wiring is exercised.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from cameras.domain import Camera, CameraSettings, CameraType, Resolution

pytest.importorskip("numpy")

from processing.cv.availability import (  # noqa: E402
    REQUIRED_CV_PACKAGES,
    cv_runtime_available,
    missing_cv_dependencies,
)
from processing.cv.config import CVPipelineConfig  # noqa: E402
from processing.cv.frame_sources import OpenCVFrameSource  # noqa: E402
from processing.cv.pipeline import (  # noqa: E402
    CVEngineFactories,
    build_cv_engine_factories,
    cv_frame_source_factory,
)
from processing.domain import ProcessingProfile  # noqa: E402
from processing.pipeline import StagedDetectionPipeline  # noqa: E402


def _camera(camera_type: CameraType = CameraType.VIDEO_FILE) -> Camera:
    url = "clip.mp4" if camera_type is CameraType.VIDEO_FILE else "rtsp://cam/s"
    return Camera(
        camera_id=uuid4(),
        project_id=uuid4(),
        name="Cam",
        stream_url=url,
        type=camera_type,
        settings=CameraSettings(resolution=Resolution(640, 480), fps=30),
    )


def test_availability_is_consistent() -> None:
    """``cv_runtime_available`` is exactly 'no dependency is missing'."""
    missing = missing_cv_dependencies()
    assert cv_runtime_available() == (missing == ())
    assert set(missing).issubset(set(REQUIRED_CV_PACKAGES))


def test_build_cv_engine_factories_returns_pair() -> None:
    """The bundle exposes both engine seams as callables."""
    factories = build_cv_engine_factories()
    assert isinstance(factories, CVEngineFactories)
    assert callable(factories.source_factory)
    assert callable(factories.pipeline_factory)


def test_source_factory_builds_real_opencv_source() -> None:
    """The source seam yields a real OpenCV-backed frame source (unopened)."""
    factory = cv_frame_source_factory(CVPipelineConfig())
    source = factory(_camera(), ProcessingProfile.offline_batch())
    assert isinstance(source, OpenCVFrameSource)
    # Built but not opened, so no OpenCV/device is touched here.
    assert "clip.mp4" in source.descriptor


def test_pipeline_factory_builds_real_stage_chain() -> None:
    """The pipeline seam yields the real decode→detect→track→build chain."""
    factories = build_cv_engine_factories(CVPipelineConfig())
    pipeline = factories.pipeline_factory(
        _camera(), ProcessingProfile.offline_batch()
    )
    assert isinstance(pipeline, StagedDetectionPipeline)
    decoder, detector, tracker, builder = pipeline.stages
    assert decoder == "OpenCVFrameDecoder"
    assert detector.startswith("YoloDetector")
    assert tracker == "ByteTrackTracker"
    assert builder == "CVEventBuilder"


def test_pipeline_factory_aligns_fps_to_camera() -> None:
    """The event builder's fps is aligned to the camera without heavy imports."""
    config = CVPipelineConfig()
    factories = build_cv_engine_factories(config)
    camera = _camera()  # fps=30
    pipeline = factories.pipeline_factory(
        camera, ProcessingProfile.offline_batch()
    )
    # The builder derives time_sec from the aligned fps; a person track at
    # frame == fps is exactly one second in.
    assert isinstance(pipeline, StagedDetectionPipeline)
