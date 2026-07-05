"""
processing/pipeline.py
----------------------
The interchangeable pipeline stages and the composed
:class:`StagedDetectionPipeline`, realising the milestone's stage diagram::

    FrameSource → FrameDecoder → Detector → Tracker → EventBuilder → EventBus

Each stage is a :class:`~processing.ports.PipelineStage` and is fully
replaceable: :class:`StagedDetectionPipeline` accepts any decoder, detector,
tracker, and event-builder and simply threads a frame through them. The concrete
stages here are **placeholders** — deterministic and dependency-free — so the
whole framework runs end to end without YOLO, tracking, or any inference. A real
detector (YOLO, TensorRT, OpenVINO, ONNX Runtime) is introduced later by
implementing :class:`~processing.ports.Detector` and passing it in; nothing else
changes.
"""

from __future__ import annotations

from collections.abc import Sequence

from event import Event

from processing.ports import (
    BoundingBox,
    Detection,
    DetectionPipeline,
    DetectionResult,
    Detector,
    EventBuilder,
    Frame,
    FrameDecoder,
    Track,
    Tracker,
    TrackingResult,
)

__all__ = [
    "PassthroughDecoder",
    "PlaceholderDetector",
    "PlaceholderTracker",
    "PlaceholderEventBuilder",
    "StagedDetectionPipeline",
    "build_default_pipeline",
]

#: The event type published by the placeholder builder. A real builder maps
#: tracks onto the platform's concrete CV events (entry/exit/purchase); the
#: placeholder emits a single, generic, schema-stable event so the bridge to the
#: Event System is exercised without inventing detection semantics.
PLACEHOLDER_EVENT_TYPE = "object_detected"


class PassthroughDecoder(FrameDecoder):
    """
    A no-op decoder: frames arrive already decoded from the placeholder source.

    A real decoder (colour-space conversion, resize, GPU upload) replaces this
    by implementing :class:`~processing.ports.FrameDecoder`.
    """

    def process(self, item: Frame) -> Frame:
        return item


class PlaceholderDetector(Detector):
    """
    A deterministic stand-in detector.

    Emits a single fixed detection on frames whose index is a multiple of
    ``detection_interval`` (and none in between), so runs are reproducible and
    testable. It performs **no inference** — it is the seam a real back-end
    plugs into.
    """

    def __init__(self, *, detection_interval: int = 1, label: str = "person") -> None:
        if detection_interval <= 0:
            raise ValueError("detection_interval must be positive")
        self._interval = detection_interval
        self._label = label

    def process(self, item: Frame) -> DetectionResult:
        if item.index % self._interval != 0:
            return DetectionResult(frame=item, detections=())
        detection = Detection(
            label=self._label,
            confidence=1.0,
            box=BoundingBox(x=0.0, y=0.0, width=1.0, height=1.0),
        )
        return DetectionResult(frame=item, detections=(detection,))


class PlaceholderTracker(Tracker):
    """
    A trivial stand-in tracker that assigns a stable id per detection slot.

    It does **no** association across frames — the *i*-th detection in a frame
    is simply given ``track_id = i + 1``. A real tracker (SORT/ByteTrack/…)
    replaces this by implementing :class:`~processing.ports.Tracker`.
    """

    def process(self, item: DetectionResult) -> TrackingResult:
        tracks = tuple(
            Track(
                track_id=i + 1,
                label=detection.label,
                confidence=detection.confidence,
                box=detection.box,
            )
            for i, detection in enumerate(item.detections)
        )
        return TrackingResult(frame=item.frame, tracks=tracks)


class PlaceholderEventBuilder(EventBuilder):
    """
    Builds one generic event per track, stamped with the camera's source.

    Every event carries ``track_id``, ``frame``, and ``time_sec`` in its payload
    — the same keys the platform's CV events expect — so a real builder can
    later emit typed entry/exit events without changing the pipeline's shape.

    Args:
        source: The stable ``event_source`` of the owning camera/job; stamped as
            each event's ``source`` so downstream consumers can attribute it.
        fps: Frames per second used to derive ``time_sec`` from the frame index.
    """

    def __init__(self, *, source: str, fps: int = 25) -> None:
        if not source:
            raise ValueError("event source must not be empty")
        self._source = source
        self._fps = fps if fps > 0 else 1

    def process(self, item: TrackingResult) -> Sequence[Event]:
        frame = item.frame
        time_sec = float(frame.index) / float(self._fps)
        events: list[Event] = []
        for track in item.tracks:
            events.append(
                Event(
                    event_type=PLACEHOLDER_EVENT_TYPE,
                    source=self._source,
                    payload={
                        "track_id": track.track_id,
                        "frame": frame.index,
                        "time_sec": time_sec,
                        "label": track.label,
                        "confidence": track.confidence,
                        "box": track.box.to_dict(),
                    },
                    metadata={"stage": "placeholder", "detected_at": frame.timestamp.isoformat()},
                )
            )
        return events


class StagedDetectionPipeline(DetectionPipeline):
    """
    Composes a decoder, detector, tracker, and event-builder into one pipeline.

    :meth:`process` threads a frame through the four stages in order and returns
    the built events. Because it holds the stages behind their abstract types,
    each can be swapped for a different implementation independently.
    """

    def __init__(
        self,
        *,
        decoder: FrameDecoder,
        detector: Detector,
        tracker: Tracker,
        event_builder: EventBuilder,
    ) -> None:
        self._decoder = decoder
        self._detector = detector
        self._tracker = tracker
        self._event_builder = event_builder

    @property
    def stages(self) -> tuple[str, str, str, str]:
        """The ordered names of the composed stages (for introspection)."""
        return (
            self._decoder.name,
            self._detector.name,
            self._tracker.name,
            self._event_builder.name,
        )

    def process(self, frame: Frame) -> Sequence[Event]:
        decoded = self._decoder.process(frame)
        detections = self._detector.process(decoded)
        tracks = self._tracker.process(detections)
        return self._event_builder.process(tracks)


def build_default_pipeline(
    *, source: str, fps: int = 25, detection_interval: int = 1
) -> StagedDetectionPipeline:
    """
    Build the default all-placeholder pipeline for a given camera source.

    Args:
        source: The camera/job ``event_source`` stamped on every built event.
        fps: Frames per second used to derive event timestamps.
        detection_interval: Run the placeholder detector every *n*-th frame.

    Returns:
        A :class:`StagedDetectionPipeline` wired with the placeholder stages.
    """
    return StagedDetectionPipeline(
        decoder=PassthroughDecoder(),
        detector=PlaceholderDetector(detection_interval=detection_interval),
        tracker=PlaceholderTracker(),
        event_builder=PlaceholderEventBuilder(source=source, fps=fps),
    )
