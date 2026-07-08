"""
processing/cv/config.py
-----------------------
Immutable configuration value objects for the Computer Vision runtime.

These frozen dataclasses are the *tuning knobs* of the real adapters — the
detector, tracker, decoder, and event builder — kept separate from the frozen
:class:`~processing.domain.ProcessingProfile` (which tunes the runtime loop, not
the CV back-ends). Everything here is pure data: no OpenCV, Torch, or Ultralytics
import, so configuration can be constructed, serialised, and unit-tested with no
heavy dependency present.

A single :class:`CVPipelineConfig` fully describes one camera's CV pipeline and
is what :func:`processing.cv.pipeline.build_cv_pipeline` consumes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from processing.cv.geometry import Point

__all__ = [
    "Device",
    "YoloVariant",
    "DetectorConfig",
    "TrackerConfig",
    "DecoderConfig",
    "LineCrossingConfig",
    "CashierZoneConfig",
    "EntryZoneConfig",
    "EventBuilderConfig",
    "CVPipelineConfig",
]


class Device(str, Enum):
    """
    The compute device a detector runs on.

    ``AUTO`` lets the back-end pick CUDA when available and fall back to CPU,
    honouring the milestone's "GPU optional, CPU supported" requirement without
    the caller having to probe hardware.
    """

    AUTO = "auto"
    CPU = "cpu"
    CUDA = "cuda"
    MPS = "mps"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class YoloVariant(str, Enum):
    """
    The supported YOLO model families.

    Both are loaded through the *same* Ultralytics ``YOLO`` entry point (which
    infers the architecture from the weights file), so adding a future family is
    a new member here plus a default weight name — no adapter change. The value
    is advisory metadata; the actual architecture follows ``model_path``.
    """

    YOLOV8 = "yolov8"
    YOLO11 = "yolo11"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


@dataclass(frozen=True, slots=True)
class DetectorConfig:
    """
    Tuning for the YOLO detector adapter.

    Attributes:
        model_path: Path or Ultralytics auto-download name of the weights
            (e.g. ``yolov8n.pt`` / ``yolo11n.pt``).
        variant: The advisory :class:`YoloVariant` (metadata; the architecture
            is inferred from ``model_path`` by Ultralytics).
        device: The :class:`Device` to run inference on.
        confidence: Minimum detection confidence to keep (``0..1``).
        iou: IoU threshold for non-maximum suppression (``0..1``).
        classes: Class ids to keep (COCO ``0`` == person by default).
        image_size: Inference image size (square), in pixels.
        half: Use FP16 inference (only meaningful on CUDA).
        max_detections: Upper bound on detections per frame.
    """

    model_path: str = "yolov8n.pt"
    variant: YoloVariant = YoloVariant.YOLOV8
    device: Device = Device.AUTO
    confidence: float = 0.25
    iou: float = 0.45
    classes: tuple[int, ...] = (0,)
    image_size: int = 640
    half: bool = False
    max_detections: int = 300

    def __post_init__(self) -> None:
        if not self.model_path:
            raise ValueError("detector model_path must not be empty")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("detector confidence must be in [0, 1]")
        if not 0.0 <= self.iou <= 1.0:
            raise ValueError("detector iou must be in [0, 1]")
        if self.image_size <= 0:
            raise ValueError("detector image_size must be positive")
        if self.max_detections <= 0:
            raise ValueError("detector max_detections must be positive")


@dataclass(frozen=True, slots=True)
class TrackerConfig:
    """
    Tuning for the ByteTrack tracker adapter (maps to ``supervision.ByteTrack``).

    Attributes:
        activation_threshold: Detection confidence required to start a track.
        lost_track_buffer: Frames a lost track is retained before deletion.
        minimum_matching_threshold: IoU threshold for associating detections.
        frame_rate: Source frame rate, used by ByteTrack's motion model.
        minimum_consecutive_frames: Frames a track must persist to be reported.
    """

    activation_threshold: float = 0.25
    lost_track_buffer: int = 30
    minimum_matching_threshold: float = 0.8
    frame_rate: int = 25
    minimum_consecutive_frames: int = 1

    def __post_init__(self) -> None:
        if not 0.0 <= self.activation_threshold <= 1.0:
            raise ValueError("tracker activation_threshold must be in [0, 1]")
        if not 0.0 <= self.minimum_matching_threshold <= 1.0:
            raise ValueError("tracker minimum_matching_threshold must be in [0, 1]")
        if self.lost_track_buffer < 0:
            raise ValueError("tracker lost_track_buffer must not be negative")
        if self.frame_rate <= 0:
            raise ValueError("tracker frame_rate must be positive")
        if self.minimum_consecutive_frames <= 0:
            raise ValueError("tracker minimum_consecutive_frames must be positive")


@dataclass(frozen=True, slots=True)
class DecoderConfig:
    """
    Tuning for the real frame decoder.

    Attributes:
        target_width: Resize width in pixels, or ``None`` to keep the source
            width. Both dimensions must be set together to resize.
        target_height: Resize height in pixels, or ``None`` to keep the source
            height.
        to_rgb: Convert BGR (OpenCV's native order) to RGB. Ultralytics accepts
            BGR arrays, so this defaults to ``False`` to avoid a needless copy.
        ensure_contiguous: Ensure the pixel array is C-contiguous (inference
            back-ends require this; a no-op when already contiguous).
    """

    target_width: int | None = None
    target_height: int | None = None
    to_rgb: bool = False
    ensure_contiguous: bool = True

    def __post_init__(self) -> None:
        if (self.target_width is None) != (self.target_height is None):
            raise ValueError(
                "decoder target_width and target_height must be set together"
            )
        if self.target_width is not None and self.target_width <= 0:
            raise ValueError("decoder target_width must be positive")
        if self.target_height is not None and self.target_height <= 0:
            raise ValueError("decoder target_height must be positive")

    @property
    def resizes(self) -> bool:
        """Whether this decoder resizes frames."""
        return self.target_width is not None and self.target_height is not None


@dataclass(frozen=True, slots=True)
class LineCrossingConfig:
    """
    An entry/exit counting line and how to interpret a crossing.

    Attributes:
        start: One endpoint of the line, ``(x, y)`` in pixels.
        end: The other endpoint of the line.
        entry_direction: Which crossing direction counts as an *entry* — one of
            ``"right"``, ``"left"``, ``"up"``, ``"down"`` (matches the legacy
            entrance counter's sign convention).
        cooldown_seconds: Minimum time between two counted crossings for one
            track (debounces jitter on the line).
    """

    start: Point
    end: Point
    entry_direction: str = "right"
    cooldown_seconds: float = 1.0

    def __post_init__(self) -> None:
        if self.start == self.end:
            raise ValueError("line start and end must differ")
        if self.entry_direction not in ("right", "left", "up", "down"):
            raise ValueError(
                "entry_direction must be one of right/left/up/down"
            )
        if self.cooldown_seconds < 0:
            raise ValueError("cooldown_seconds must not be negative")


@dataclass(frozen=True, slots=True)
class CashierZoneConfig:
    """
    A polygon that, when dwelt in long enough, yields a purchase.

    Attributes:
        polygon: The zone as an ordered sequence of ``(x, y)`` vertices (>= 3).
        min_seconds: Consecutive seconds inside the zone required to count a
            purchase (matches the legacy indoor cashier rule).
    """

    polygon: tuple[Point, ...]
    min_seconds: float = 3.0

    def __post_init__(self) -> None:
        if len(self.polygon) < 3:
            raise ValueError("cashier zone polygon needs at least 3 vertices")
        if self.min_seconds <= 0:
            raise ValueError("cashier zone min_seconds must be positive")


@dataclass(frozen=True, slots=True)
class EntryZoneConfig:
    """
    A polygon that counts an *entry* when a track first steps into it.

    Unlike :class:`LineCrossingConfig` (a directed 2-point line), an entry zone is
    an area drawn over a doorway/threshold: a track whose foot transitions from
    outside to inside the polygon yields one :class:`~event_types.EntryEvent`
    (debounced per track by ``cooldown_seconds``). It lets the visual zone editor
    drive visitor counting with the same polygon primitive it already draws.

    Attributes:
        polygon: The zone as an ordered sequence of ``(x, y)`` vertices (>= 3).
        cooldown_seconds: Minimum time between two counted entries for one track.
    """

    polygon: tuple[Point, ...]
    cooldown_seconds: float = 2.0

    def __post_init__(self) -> None:
        if len(self.polygon) < 3:
            raise ValueError("entry zone polygon needs at least 3 vertices")
        if self.cooldown_seconds < 0:
            raise ValueError("entry zone cooldown_seconds must not be negative")


@dataclass(frozen=True, slots=True)
class EventBuilderConfig:
    """
    Tuning for the CV event builder (tracks → entry/exit/purchase events).

    A ``None`` line disables entry/exit detection; a ``None`` cashier zone
    disables purchase detection, so a camera can produce any subset of the three
    event types without a code change.

    Attributes:
        fps: Frames per second, used to derive ``time_sec`` and dwell seconds.
        line: The optional entry/exit :class:`LineCrossingConfig`.
        entry_zone: The optional :class:`EntryZoneConfig` (polygon-based entry
            counting; complements or replaces the line for visitor counts).
        cashier_zone: The optional :class:`CashierZoneConfig`.
        track_timeout_frames: Drop per-track state after this many unseen frames
            (bounds memory on long-running streams).
    """

    fps: int = 25
    line: LineCrossingConfig | None = None
    entry_zone: EntryZoneConfig | None = None
    cashier_zone: CashierZoneConfig | None = None
    track_timeout_frames: int = 300

    def __post_init__(self) -> None:
        if self.fps <= 0:
            raise ValueError("event builder fps must be positive")
        if self.track_timeout_frames <= 0:
            raise ValueError("track_timeout_frames must be positive")


@dataclass(frozen=True, slots=True)
class CVPipelineConfig:
    """
    The full configuration of one camera's CV pipeline.

    Bundles the four stage configs so a single value fully describes a pipeline,
    keeping :func:`processing.cv.pipeline.build_cv_pipeline` a one-argument
    factory.
    """

    detector: DetectorConfig = field(default_factory=DetectorConfig)
    tracker: TrackerConfig = field(default_factory=TrackerConfig)
    decoder: DecoderConfig = field(default_factory=DecoderConfig)
    events: EventBuilderConfig = field(default_factory=EventBuilderConfig)
