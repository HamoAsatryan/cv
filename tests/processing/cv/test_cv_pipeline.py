"""Tests for CV pipeline composition and the engine factory seam."""

from __future__ import annotations

from uuid import uuid4

from cameras.domain import Camera, CameraSettings, CameraType, Resolution
from event_types import EntryEvent

from processing.cv.config import (
    CVPipelineConfig,
    DecoderConfig,
    EventBuilderConfig,
    LineCrossingConfig,
)
from processing.cv.pipeline import (
    align_config_to_camera,
    build_cv_pipeline,
    cv_pipeline_factory,
)
from processing.domain import ProcessingProfile
from processing.pipeline import StagedDetectionPipeline
from processing.ports import BoundingBox, Detection
from tests.processing.cv.conftest import ListDetector, PassthroughTracker, make_frame

LINE = LineCrossingConfig(
    start=(100.0, 0.0), end=(100.0, 200.0), entry_direction="left", cooldown_seconds=1.0
)


def _detection(center_x: float) -> Detection:
    return Detection(
        label="person",
        confidence=0.9,
        box=BoundingBox(x=center_x - 5.0, y=0.0, width=10.0, height=20.0),
    )


def _camera(fps: int) -> Camera:
    return Camera(
        camera_id=uuid4(),
        project_id=uuid4(),
        name="Cam",
        stream_url="rtsp://cam/stream",
        type=CameraType.RTSP,
        settings=CameraSettings(resolution=Resolution(640, 480), fps=fps),
    )


def test_pipeline_threads_stages_and_builds_events() -> None:
    config = CVPipelineConfig(
        decoder=DecoderConfig(), events=EventBuilderConfig(fps=25, line=LINE)
    )
    # Frame 0: left of the line; frame 1: right of the line ⇒ one crossing.
    positions = {0: 50.0, 1: 150.0}
    pipeline = build_cv_pipeline(
        source="camera:x",
        config=config,
        detector=ListDetector(lambda i: [_detection(positions[i])]),
        tracker=PassthroughTracker(),
    )
    assert isinstance(pipeline, StagedDetectionPipeline)

    assert pipeline.process(make_frame(0)) == []
    events = list(pipeline.process(make_frame(1)))
    assert len(events) == 1
    assert isinstance(events[0], EntryEvent)


def test_pipeline_stage_names_are_introspectable() -> None:
    pipeline = build_cv_pipeline(source="camera:x", config=CVPipelineConfig())
    assert pipeline.stages[0] == "OpenCVFrameDecoder"
    assert "YoloDetector" in pipeline.stages[1]
    assert pipeline.stages[2] == "ByteTrackTracker"
    assert pipeline.stages[3] == "CVEventBuilder"


def test_align_config_to_camera_matches_fps() -> None:
    aligned = align_config_to_camera(CVPipelineConfig(), _camera(fps=30))
    assert aligned.events.fps == 30
    assert aligned.tracker.frame_rate == 30


def test_factory_builds_a_pipeline_for_a_camera() -> None:
    factory = cv_pipeline_factory(CVPipelineConfig())
    pipeline = factory(_camera(fps=15), ProcessingProfile.realtime())
    assert isinstance(pipeline, StagedDetectionPipeline)
    assert "YoloDetector" in pipeline.stages[1]
