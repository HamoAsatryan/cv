"""
processing/cv/trackers.py
-------------------------
:class:`ByteTrackTracker` — the real :class:`~processing.ports.Tracker` adapter,
backed by ByteTrack via the ``supervision`` library.

It consumes a :class:`~processing.ports.DetectionResult` (raw detections for one
frame), associates them with persistent track identities across frames, and
emits a :class:`~processing.ports.TrackingResult`. The ByteTrack instance is
stateful across frames — legitimate, since one tracker instance is driven
sequentially by a single :class:`~processing.processor.PipelineCameraProcessor`.

``supervision`` is imported lazily, so composing a pipeline never requires it; a
missing library surfaces as a typed
:class:`~processing.cv.errors.DependencyMissingError` when the tracker first
runs. A pre-built tracker may be injected for testing/other back-ends.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from processing.cv.config import TrackerConfig
from processing.cv.errors import DependencyMissingError
from processing.ports import (
    BoundingBox,
    Detection,
    DetectionResult,
    Track,
    Tracker,
    TrackingResult,
)

__all__ = ["ByteTrackTracker"]


class ByteTrackTracker(Tracker):
    """
    ByteTrack multi-object tracker adapter.

    Args:
        config: The :class:`TrackerConfig` mapped onto ``supervision.ByteTrack``.
        tracker: A pre-built tracker exposing ``update_with_detections`` (an
            ``supervision.ByteTrack`` or a compatible fake). When ``None`` it is
            lazily constructed from ``config`` on first use.
    """

    def __init__(self, config: TrackerConfig, *, tracker: Any | None = None) -> None:
        self._config = config
        self._tracker = tracker
        # A stable, order-of-appearance mapping between detection labels and the
        # integer class ids ByteTrack carries through association.
        self._label_to_id: dict[str, int] = {}
        self._id_to_label: dict[int, str] = {}

    def process(self, item: DetectionResult) -> TrackingResult:
        sv = _import_supervision()
        tracker = self._ensure_tracker(sv)
        detections = self._to_sv_detections(sv, item.detections)
        tracked = tracker.update_with_detections(detections)
        return TrackingResult(frame=item.frame, tracks=self._to_tracks(tracked))

    def _ensure_tracker(self, sv: Any) -> Any:
        """Return the ByteTrack instance, lazily constructing it if needed."""
        if self._tracker is None:
            self._tracker = sv.ByteTrack(
                track_activation_threshold=self._config.activation_threshold,
                lost_track_buffer=self._config.lost_track_buffer,
                minimum_matching_threshold=self._config.minimum_matching_threshold,
                frame_rate=self._config.frame_rate,
                minimum_consecutive_frames=self._config.minimum_consecutive_frames,
            )
        return self._tracker

    def _class_id_for(self, label: str) -> int:
        """Return a stable integer class id for ``label`` (assigning on first use)."""
        class_id = self._label_to_id.get(label)
        if class_id is None:
            class_id = len(self._label_to_id)
            self._label_to_id[label] = class_id
            self._id_to_label[class_id] = label
        return class_id

    def _to_sv_detections(self, sv: Any, detections: Any) -> Any:
        """Convert our detections into a ``supervision.Detections`` bundle."""
        items: list[Detection] = list(detections)
        if not items:
            return sv.Detections(
                xyxy=np.empty((0, 4), dtype=float),
                confidence=np.empty((0,), dtype=float),
                class_id=np.empty((0,), dtype=int),
            )
        xyxy = np.array(
            [
                [d.box.x, d.box.y, d.box.x + d.box.width, d.box.y + d.box.height]
                for d in items
            ],
            dtype=float,
        )
        confidence = np.array([d.confidence for d in items], dtype=float)
        class_id = np.array([self._class_id_for(d.label) for d in items], dtype=int)
        return sv.Detections(xyxy=xyxy, confidence=confidence, class_id=class_id)

    def _to_tracks(self, tracked: Any) -> tuple[Track, ...]:
        """Map a tracked ``supervision.Detections`` bundle onto our tracks."""
        tracker_id = getattr(tracked, "tracker_id", None)
        if tracker_id is None:
            return ()
        xyxy = tracked.xyxy
        confidence = getattr(tracked, "confidence", None)
        class_id = getattr(tracked, "class_id", None)

        tracks: list[Track] = []
        for i in range(len(tracked)):
            raw_id = tracker_id[i]
            if raw_id is None:
                continue
            x1, y1, x2, y2 = (float(v) for v in xyxy[i][:4])
            conf = float(confidence[i]) if confidence is not None else 1.0
            code = int(class_id[i]) if class_id is not None else 0
            label = self._id_to_label.get(code, str(code))
            tracks.append(
                Track(
                    track_id=int(raw_id),
                    label=label,
                    confidence=conf,
                    box=BoundingBox(x=x1, y=y1, width=x2 - x1, height=y2 - y1),
                )
            )
        return tuple(tracks)


def _import_supervision() -> Any:
    """Import ``supervision`` lazily, raising a typed error when it is absent."""
    try:
        import supervision as sv  # noqa: PLC0415 - lazy import of heavy dep
    except ImportError as exc:  # pragma: no cover - exercised only without deps
        raise DependencyMissingError(
            "supervision", purpose="ByteTrack multi-object tracking"
        ) from exc
    return sv
