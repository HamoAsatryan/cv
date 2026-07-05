"""
tests/processing/cv/test_cv_engine_integration_video.py
--------------------------------------------------------
End-to-end integration of the **real CV runtime through the frozen engine**,
driven by a genuine ``.mp4`` file decoded by a real ``cv2.VideoCapture``.

The execution path exercised here is the milestone's target path::

    Camera → OpenCV VideoCapture → OpenCVFrameDecoder → detector
           → supervision.ByteTrack → CVEventBuilder → EventBusFrameSink → EventBus

using the production :func:`~processing.cv.pipeline.cv_frame_source_factory`,
:func:`~processing.cv.pipeline.build_cv_pipeline`, the real
:class:`~processing.cv.trackers.ByteTrackTracker`, the real
:class:`~processing.cv.event_builder.CVEventBuilder`, and the frozen
:class:`~processing.engine.LocalProcessingEngine` running on a background thread.

Only YOLO weight *inference* is stood in for (a scripted person detector), so the
test is deterministic and offline — no ~6 MB weight download. The genuine
"decode a real MP4 with OpenCV" half of the pipeline is real. An opt-in test
(``RIP_CV_REAL_WEIGHTS=1``) runs the true :class:`~processing.cv.detectors.YoloDetector`
end-to-end on the same MP4 for anyone who wants the full real path.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

import pytest

from cameras.domain import Camera, CameraSettings, CameraType, Resolution
from event import Event
from event_types import EntryEvent, ExitEvent, PurchaseEvent
from local_event_bus import LocalEventBus

from processing.domain import ProcessingJob, ProcessingProfile, ProcessingState
from processing.engine import LocalProcessingEngine
from processing.ports import BoundingBox, Detection
from tests.identity.conftest import FakeClock
from tests.processing.cv.conftest import ListDetector
from tests.processing.conftest import wait_until

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")
pytest.importorskip("supervision")

from processing.cv.config import (  # noqa: E402
    CVPipelineConfig,
    EventBuilderConfig,
    LineCrossingConfig,
)
from processing.cv.pipeline import (  # noqa: E402
    align_config_to_camera,
    build_cv_pipeline,
    cv_frame_source_factory,
)

_FRAME_COUNT = 12
_WIDTH = 320
_HEIGHT = 240
_FPS = 25
# A vertical counting line; a person drifting left→right crosses it.
_LINE = LineCrossingConfig(
    start=(_WIDTH / 2.0, 0.0),
    end=(_WIDTH / 2.0, float(_HEIGHT)),
    entry_direction="left",
    cooldown_seconds=0.5,
)


@pytest.fixture
def sample_mp4(tmp_path: Path) -> Path:
    """Write a short real ``.mp4`` (mp4v) and return its path (skip if unwritable)."""
    path = tmp_path / "clip.mp4"
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, float(_FPS), (_WIDTH, _HEIGHT))
    if not writer.isOpened():
        writer.release()
        pytest.skip("no mp4v/mp4 writer available in this OpenCV build")
    try:
        for _ in range(_FRAME_COUNT):
            # Content is irrelevant (the detector is scripted); the point is that
            # a real MP4 is muxed and later demuxed/decoded by cv2.VideoCapture.
            writer.write(np.zeros((_HEIGHT, _WIDTH, 3), dtype=np.uint8))
    finally:
        writer.release()
    if not path.exists() or path.stat().st_size == 0:
        pytest.skip("OpenCV produced no MP4 output in this environment")
    return path


def _video_camera(path: Path) -> Camera:
    return Camera(
        camera_id=uuid4(),
        project_id=uuid4(),
        name="Clip",
        stream_url=str(path),
        type=CameraType.VIDEO_FILE,
        settings=CameraSettings(resolution=Resolution(_WIDTH, _HEIGHT), fps=_FPS),
    )


def _job(camera: Camera) -> ProcessingJob:
    return ProcessingJob(
        job_id=uuid4(),
        camera_id=camera.camera_id,
        project_id=camera.project_id,
        name="clip-job",
        profile=ProcessingProfile.offline_batch(),
    )


def _person_crossing(frame_index: int) -> Sequence[Detection]:
    """One person whose box centre drifts across the line at x = WIDTH/2."""
    center_x = 30.0 + frame_index * 25.0
    return (
        Detection(
            label="person",
            confidence=0.9,
            box=BoundingBox(x=center_x - 20.0, y=90.0, width=40.0, height=80.0),
        ),
    )


def _collect_cv_events(bus: LocalEventBus) -> list[Event]:
    collected: list[Event] = []
    for event_type in (EntryEvent, ExitEvent, PurchaseEvent):
        bus.subscribe(event_type, collected.append)
    return collected


def test_engine_processes_real_mp4_through_cv_pipeline(sample_mp4: Path) -> None:
    """A real MP4 is decoded by OpenCV and driven to a CV event on the bus."""
    bus = LocalEventBus()
    cv_events = _collect_cv_events(bus)
    camera = _video_camera(sample_mp4)
    job = _job(camera)

    # Real config, real ByteTrack + CVEventBuilder; only YOLO inference is
    # stood in for (scripted detector) so no weight download is needed.
    config = CVPipelineConfig(events=EventBuilderConfig(fps=_FPS, line=_LINE))

    def pipeline_factory(cam: Camera, profile: ProcessingProfile):
        aligned = align_config_to_camera(config, cam)
        return build_cv_pipeline(
            source=cam.event_source,
            config=aligned,
            detector=ListDetector(_person_crossing),
        )

    engine = LocalProcessingEngine(
        bus=bus,
        clock=FakeClock(),
        source_factory=cv_frame_source_factory(config),  # real cv2.VideoCapture
        pipeline_factory=pipeline_factory,
    )
    try:
        engine.start(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.COMPLETED,
            timeout=15.0,
        )
        session = engine.status(job.job_id)
        assert session is not None
        assert session.state is ProcessingState.COMPLETED
        assert session.frames_processed >= 1  # real frames decoded from the MP4
        assert session.events_published >= 1
    finally:
        engine.close()

    assert any(isinstance(e, (EntryEvent, ExitEvent)) for e in cv_events)


def test_container_use_cv_wires_real_opencv_source(tmp_path: Path) -> None:
    """
    ``build_processing_container(use_cv=True)`` makes the engine capture with
    real OpenCV — proven by a missing video file surfacing as a job ``ERROR``
    (the placeholder source would happily stream synthetic frames instead).
    """
    from identity.config import IdentityConfig

    from processing.api.container import build_processing_container

    container = build_processing_container(
        IdentityConfig.for_testing(), use_cv=True
    )
    try:
        engine = container.engine
        missing = tmp_path / "nope.mp4"  # never created
        camera = _video_camera(missing)
        job = _job(camera)
        engine.start(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.ERROR,
            timeout=15.0,
        )
    finally:
        container.close()


@pytest.mark.skipif(
    os.environ.get("RIP_CV_REAL_WEIGHTS") != "1",
    reason="set RIP_CV_REAL_WEIGHTS=1 to run the real YOLO detector "
    "(downloads weights on first use)",
)
def test_engine_processes_real_mp4_through_real_yolo(sample_mp4: Path) -> None:
    """Opt-in: the full production path with the genuine YOLO detector."""
    pytest.importorskip("ultralytics")
    from processing.cv.pipeline import build_cv_engine_factories

    bus = LocalEventBus()
    published: list[Event] = []
    bus.subscribe(Event, published.append)
    camera = _video_camera(sample_mp4)
    job = _job(camera)

    factories = build_cv_engine_factories(
        CVPipelineConfig(events=EventBuilderConfig(fps=_FPS, line=_LINE))
    )
    engine = LocalProcessingEngine(
        bus=bus,
        clock=FakeClock(),
        source_factory=factories.source_factory,
        pipeline_factory=factories.pipeline_factory,
    )
    try:
        engine.start(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.COMPLETED,
            timeout=120.0,
        )
        session = engine.status(job.job_id)
        assert session is not None
        assert session.state is ProcessingState.COMPLETED
        assert session.frames_processed >= 1
    finally:
        engine.close()
