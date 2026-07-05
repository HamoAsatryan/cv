"""Unit tests for the interchangeable pipeline stages and their composition."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from event import Event

from processing.pipeline import (
    PlaceholderDetector,
    PlaceholderEventBuilder,
    PlaceholderTracker,
    StagedDetectionPipeline,
    build_default_pipeline,
)
from processing.ports import (
    BoundingBox,
    Detection,
    DetectionResult,
    Frame,
    Track,
    TrackingResult,
)

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _frame(index: int) -> Frame:
    return Frame(index=index, timestamp=NOW, width=640, height=480, data=None)


def test_detector_emits_on_interval_only() -> None:
    detector = PlaceholderDetector(detection_interval=2)
    assert len(detector.process(_frame(0)).detections) == 1
    assert len(detector.process(_frame(1)).detections) == 0
    assert len(detector.process(_frame(2)).detections) == 1


def test_tracker_assigns_stable_ids() -> None:
    detections = (
        Detection("person", 1.0, BoundingBox(0, 0, 1, 1)),
        Detection("person", 1.0, BoundingBox(1, 1, 1, 1)),
    )
    result = PlaceholderTracker().process(
        DetectionResult(frame=_frame(0), detections=detections)
    )
    assert [t.track_id for t in result.tracks] == [1, 2]


def test_event_builder_stamps_source_and_payload() -> None:
    builder = PlaceholderEventBuilder(source="camera:abc", fps=25)
    tracks = TrackingResult(
        frame=_frame(50),
        tracks=(
            Track(track_id=7, label="person", confidence=0.9, box=BoundingBox(0, 0, 1, 1)),
        ),
    )
    events = builder.process(tracks)
    assert len(events) == 1
    event = events[0]
    assert isinstance(event, Event)
    assert event.source == "camera:abc"
    assert event.payload["track_id"] == 7
    assert event.payload["frame"] == 50
    assert event.payload["time_sec"] == 2.0


def test_event_builder_requires_source() -> None:
    with pytest.raises(ValueError):
        PlaceholderEventBuilder(source="", fps=25)


def test_staged_pipeline_threads_all_stages() -> None:
    pipeline = build_default_pipeline(source="camera:xyz", fps=10)
    assert isinstance(pipeline, StagedDetectionPipeline)
    events = pipeline.process(_frame(0))
    assert len(events) == 1
    assert events[0].source == "camera:xyz"
    # Stage names are introspectable for debugging/observability.
    assert pipeline.stages[1] == "PlaceholderDetector"


def test_staged_pipeline_no_detection_off_interval() -> None:
    pipeline = build_default_pipeline(
        source="camera:xyz", fps=10, detection_interval=5
    )
    assert pipeline.process(_frame(3)) == []
