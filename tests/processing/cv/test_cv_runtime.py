"""
End-to-end integration test of the full CV runtime:

    FakeCapture → Decoder → YOLO(FakeModel) → ByteTrack → CVEventBuilder → EventBus

Uses a real ``supervision.ByteTrack`` and the frozen
:class:`~processing.processor.PipelineCameraProcessor`; only the camera hardware
and YOLO weights are faked, so the whole wiring is exercised without Torch.
"""

from __future__ import annotations

from uuid import uuid4

import numpy as np
import pytest

from cameras.domain import Camera, CameraSettings, CameraType, Resolution
from event import Event
from event_types import EntryEvent, ExitEvent, PurchaseEvent
from local_event_bus import LocalEventBus

from processing.cv.config import CVPipelineConfig, EventBuilderConfig, LineCrossingConfig
from processing.cv.runtime import build_cv_camera_processor
from processing.domain import ProcessingProfile, ProcessingState
from tests.identity.conftest import FakeClock
from tests.processing.cv.conftest import FakeCapture, FakeYoloModel

pytest.importorskip("supervision")

LINE = LineCrossingConfig(
    start=(100.0, 0.0), end=(100.0, 400.0), entry_direction="left", cooldown_seconds=0.5
)


def _camera() -> Camera:
    return Camera(
        camera_id=uuid4(),
        project_id=uuid4(),
        name="Front Door",
        stream_url="rtsp://cam/stream",
        type=CameraType.RTSP,
        settings=CameraSettings(resolution=Resolution(640, 480), fps=25),
    )


def _boxes_for(frame_index: int) -> list[tuple[float, float, float, float, float, int]]:
    # A single person drifting left→right, crossing x=100 between frames 2 and 3.
    center = 30.0 + frame_index * 25.0
    return [(center - 20.0, 100.0, center + 20.0, 180.0, 0.9, 0)]


def test_full_cv_runtime_publishes_entry_event() -> None:
    bus = LocalEventBus()
    collected: list[Event] = []
    # LocalEventBus dispatches by exact type, so subscribe to each concrete CV
    # event the builder can emit.
    for event_type in (EntryEvent, ExitEvent, PurchaseEvent):
        bus.subscribe(event_type, collected.append)

    camera = _camera()
    config = CVPipelineConfig(events=EventBuilderConfig(fps=25, line=LINE))
    capture = FakeCapture([np.zeros((4, 4, 3), dtype=np.uint8) for _ in range(6)])

    processor = build_cv_camera_processor(
        job_id=uuid4(),
        camera=camera,
        profile=ProcessingProfile.offline_batch(),
        bus=bus,
        clock=FakeClock(),
        config=config,
        model=FakeYoloModel(_boxes_for),
        capture=capture,
    )
    processor.run()  # finite source ⇒ blocks until COMPLETED

    session = processor.session()
    assert session.state is ProcessingState.COMPLETED
    assert session.frames_processed == 6
    assert any(isinstance(e, EntryEvent) for e in collected)
    assert session.events_published >= 1
    assert capture.released is True
