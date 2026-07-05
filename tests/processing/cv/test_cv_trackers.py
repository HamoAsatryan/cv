"""Tests for the ByteTrack tracker adapter (real supervision.ByteTrack)."""

from __future__ import annotations

import pytest

from processing.cv.config import TrackerConfig
from processing.cv.trackers import ByteTrackTracker
from processing.ports import BoundingBox, Detection, DetectionResult
from tests.processing.cv.conftest import make_frame

pytest.importorskip("supervision")


def _detection(x: float, y: float, *, conf: float = 0.9) -> Detection:
    return Detection(
        label="person", confidence=conf, box=BoundingBox(x=x, y=y, width=40.0, height=80.0)
    )


def _result(frame_index: int, detections: list[Detection]) -> DetectionResult:
    return DetectionResult(frame=make_frame(frame_index), detections=tuple(detections))


def test_stable_track_ids_across_frames() -> None:
    tracker = ByteTrackTracker(
        TrackerConfig(activation_threshold=0.1, minimum_consecutive_frames=1)
    )
    ids_per_frame: list[set[int]] = []
    for frame_index in range(4):
        # A person drifting slowly to the right (consistent across frames).
        detection = _detection(100.0 + frame_index * 5.0, 100.0)
        tracks = tracker.process(_result(frame_index, [detection])).tracks
        ids_per_frame.append({t.track_id for t in tracks})

    confirmed = [ids for ids in ids_per_frame if ids]
    assert confirmed, "ByteTrack never confirmed a track"
    # Once confirmed, the id should remain stable for the moving person.
    assert len(set().union(*confirmed)) == 1


def test_labels_are_preserved_through_tracking() -> None:
    tracker = ByteTrackTracker(
        TrackerConfig(activation_threshold=0.1, minimum_consecutive_frames=1)
    )
    tracks: list = []
    for frame_index in range(3):
        result = _result(frame_index, [_detection(200.0, 200.0)])
        tracks = list(tracker.process(result).tracks)
    assert tracks
    assert all(t.label == "person" for t in tracks)


def test_empty_detections_yield_no_tracks() -> None:
    tracker = ByteTrackTracker(TrackerConfig())
    result = tracker.process(_result(0, []))
    assert result.tracks == ()
    assert result.frame.index == 0
