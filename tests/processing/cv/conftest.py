"""
tests/processing/cv/conftest.py
-------------------------------
Shared fakes and factories for the Computer Vision runtime tests.

These let the real adapters and pipeline be exercised deterministically without
the heavy optional stack (Torch/Ultralytics), by injecting:

* :class:`FakeCapture` — a ``cv2.VideoCapture``-shaped source of scripted frames.
* :class:`FakeYoloModel` — an Ultralytics-``YOLO``-shaped detector returning
  scripted boxes per frame (so no real weights/inference are needed).
* :class:`ListDetector` / :class:`PassthroughTracker` — trivial stage stand-ins
  for pipeline wiring tests.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Any

import numpy as np

from processing.ports import (
    BoundingBox,
    Detection,
    DetectionResult,
    Detector,
    Frame,
    Track,
    Tracker,
    TrackingResult,
)

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)

#: One scripted detection: ``(x1, y1, x2, y2, confidence, class_id)``.
Box = tuple[float, float, float, float, float, int]

#: Sentinel distinguishing "no data argument" from an explicit ``data=None``.
_UNSET = object()


def make_frame(
    index: int, *, width: int = 1920, height: int = 1080, data: Any = _UNSET
) -> Frame:
    """
    Build a :class:`Frame`.

    Defaults to blank NumPy pixel data; pass ``data=None`` explicitly to model a
    placeholder frame, or any array to supply real pixels.
    """
    if data is _UNSET:
        data = np.zeros((height, width, 3), dtype=np.uint8)
    return Frame(index=index, timestamp=NOW, width=width, height=height, data=data)


def make_track(track_id: int, *, x: float, y: float = 0.0, w: float = 10.0, h: float = 20.0, label: str = "person", confidence: float = 0.9) -> Track:
    """Build a single :class:`Track` at a given top-left position."""
    return Track(
        track_id=track_id,
        label=label,
        confidence=confidence,
        box=BoundingBox(x=x, y=y, width=w, height=h),
    )


def tracking_result(frame_index: int, tracks: Sequence[Track]) -> TrackingResult:
    """Build a :class:`TrackingResult` for a frame index and tracks."""
    return TrackingResult(frame=make_frame(frame_index), tracks=tuple(tracks))


class FakeCapture:
    """A ``cv2.VideoCapture``-shaped fake yielding a fixed list of frames."""

    def __init__(
        self,
        frames: Sequence[Any],
        *,
        width: int = 640,
        height: int = 480,
        opened: bool = True,
    ) -> None:
        self._frames = list(frames)
        self._width = width
        self._height = height
        self._opened = opened
        self._index = 0
        self.released = False

    def isOpened(self) -> bool:  # noqa: N802 - mirrors cv2 API
        return self._opened

    def read(self) -> tuple[bool, Any]:
        if self._index >= len(self._frames):
            return False, None
        frame = self._frames[self._index]
        self._index += 1
        return True, frame

    def get(self, prop_id: int) -> float:
        if prop_id == 3:  # CAP_PROP_FRAME_WIDTH
            return float(self._width)
        if prop_id == 4:  # CAP_PROP_FRAME_HEIGHT
            return float(self._height)
        return 0.0

    def release(self) -> None:
        self.released = True


class _FakeBoxes:
    """Ultralytics-``Results.boxes``-shaped container of NumPy arrays."""

    def __init__(self, boxes: Sequence[Box]) -> None:
        if boxes:
            self.xyxy = np.array([[b[0], b[1], b[2], b[3]] for b in boxes], dtype=float)
            self.conf = np.array([b[4] for b in boxes], dtype=float)
            self.cls = np.array([b[5] for b in boxes], dtype=float)
        else:
            self.xyxy = np.empty((0, 4), dtype=float)
            self.conf = np.empty((0,), dtype=float)
            self.cls = np.empty((0,), dtype=float)


class _FakeResult:
    def __init__(self, boxes: Sequence[Box]) -> None:
        self.boxes = _FakeBoxes(boxes)


class FakeYoloModel:
    """
    An Ultralytics-``YOLO``-shaped model returning scripted boxes per call.

    Args:
        boxes_for: Maps a zero-based call index (== frame index in a run) onto
            the detections to return for that frame.
        names: The class-id → label map (COCO person by default).
    """

    def __init__(
        self,
        boxes_for: Callable[[int], Sequence[Box]],
        *,
        names: dict[int, str] | None = None,
    ) -> None:
        self._boxes_for = boxes_for
        self.names = names if names is not None else {0: "person"}
        self.calls = 0

    def predict(self, data: Any, **kwargs: Any) -> list[_FakeResult]:
        boxes = self._boxes_for(self.calls)
        self.calls += 1
        return [_FakeResult(boxes)]


class ListDetector(Detector):
    """A detector that returns scripted detections per frame index."""

    def __init__(self, detections_for: Callable[[int], Sequence[Detection]]) -> None:
        self._detections_for = detections_for

    def process(self, item: Frame) -> DetectionResult:
        return DetectionResult(
            frame=item, detections=tuple(self._detections_for(item.index))
        )


class PassthroughTracker(Tracker):
    """A tracker that turns each detection into a track by slot index."""

    def process(self, item: DetectionResult) -> TrackingResult:
        tracks = tuple(
            Track(
                track_id=i + 1,
                label=d.label,
                confidence=d.confidence,
                box=d.box,
            )
            for i, d in enumerate(item.detections)
        )
        return TrackingResult(frame=item.frame, tracks=tracks)
