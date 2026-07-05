"""
processing/ports.py
-------------------
The Processing context's abstractions — the seams the framework is built around.

This module gathers every port the milestone calls for in one discoverable
place, split into three groups:

* **Pipeline data** — the immutable value objects that flow between stages:
  :class:`Frame`, :class:`BoundingBox`, :class:`Detection`, :class:`Track`, and
  the per-stage results :class:`DetectionResult` / :class:`TrackingResult`.
* **Pipeline interfaces** — :class:`FrameSource`, :class:`FrameSink`,
  :class:`PipelineStage` and its typed specialisations (:class:`FrameDecoder`,
  :class:`Detector`, :class:`Tracker`, :class:`EventBuilder`), and the
  :class:`DetectionPipeline` that composes them. Every stage is replaceable, so
  a future YOLO / TensorRT / OpenVINO / ONNX detector simply implements
  :class:`Detector` with no redesign elsewhere.
* **Runtime & persistence interfaces** — :class:`CameraProcessor` (one camera's
  running pipeline), :class:`ProcessingEngine` (manages many jobs),
  :class:`ProcessingJobRepository` (persists the aggregate), and
  :class:`ProcessingStateStore` (lets the runtime record terminal state changes
  it observes on its own).

Only the base :class:`~event.Event` and the Camera aggregate are referenced from
outside the context, honouring the dependency rule: Processing depends on the
Event System and Camera Management (and Composition), never on Analytics,
Storage, Dashboard, Business, or Recommendation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Generic, TypeVar
from uuid import UUID

from cameras.domain import Camera
from event import Event

from processing.domain import (
    ProcessingHealth,
    ProcessingJob,
    ProcessingSession,
    ProcessingState,
)

__all__ = [
    "BoundingBox",
    "Frame",
    "Detection",
    "Track",
    "DetectionResult",
    "TrackingResult",
    "FrameSource",
    "FrameSink",
    "PipelineStage",
    "FrameDecoder",
    "Detector",
    "Tracker",
    "EventBuilder",
    "DetectionPipeline",
    "CameraProcessor",
    "ProcessingEngine",
    "ProcessingJobRepository",
    "ProcessingStateStore",
]


# ── Pipeline data (immutable value objects) ─────────────────────────────────
@dataclass(frozen=True, slots=True)
class BoundingBox:
    """An axis-aligned bounding box in pixel coordinates."""

    x: float
    y: float
    width: float
    height: float

    def to_dict(self) -> dict[str, float]:
        """Project onto a JSON-serialisable mapping."""
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}


@dataclass(frozen=True, slots=True)
class Frame:
    """
    A single decoded video frame flowing through the pipeline.

    The pixel ``data`` is intentionally an opaque ``Any``: the framework never
    inspects it, so a real decoder can carry a NumPy array, a GPU handle, or
    ``None`` for the placeholder, without changing any stage's contract.

    Attributes:
        index: Monotonic frame index within the source (from ``0``).
        timestamp: UTC capture/decoding time of the frame.
        width: Frame width in pixels.
        height: Frame height in pixels.
        data: The opaque pixel payload (``None`` for placeholder frames).
    """

    index: int
    timestamp: datetime
    width: int
    height: int
    data: Any = None


@dataclass(frozen=True, slots=True)
class Detection:
    """One detected object within a frame."""

    label: str
    confidence: float
    box: BoundingBox

    def to_dict(self) -> dict[str, Any]:
        """Project onto a JSON-serialisable mapping."""
        return {
            "label": self.label,
            "confidence": self.confidence,
            "box": self.box.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class Track:
    """A detection associated with a persistent track identity across frames."""

    track_id: int
    label: str
    confidence: float
    box: BoundingBox

    def to_dict(self) -> dict[str, Any]:
        """Project onto a JSON-serialisable mapping."""
        return {
            "track_id": self.track_id,
            "label": self.label,
            "confidence": self.confidence,
            "box": self.box.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class DetectionResult:
    """The detector stage's output: the frame plus its detections."""

    frame: Frame
    detections: Sequence[Detection] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class TrackingResult:
    """The tracker stage's output: the frame plus its tracks."""

    frame: Frame
    tracks: Sequence[Track] = field(default_factory=tuple)


# ── Pipeline interfaces ─────────────────────────────────────────────────────
class FrameSource(ABC):
    """
    A source of :class:`Frame` objects — the head of the pipeline.

    Concrete adapters wrap an RTSP stream, a USB device, a video file, or (in
    future) HTTP/WebRTC. A source is opened before use and closed after; a
    ``None`` return from :meth:`read` signals end-of-stream (a finite source has
    been exhausted), which the runtime treats as normal completion.
    """

    @abstractmethod
    def open(self) -> None:
        """Acquire the underlying stream/device (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def read(self) -> Frame | None:
        """Return the next :class:`Frame`, or ``None`` at end-of-stream."""
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        """Release the underlying stream/device (idempotent)."""
        raise NotImplementedError

    @property
    @abstractmethod
    def descriptor(self) -> str:
        """A short, human-readable description of the source (for logging)."""
        raise NotImplementedError


class FrameSink(ABC):
    """
    The tail of the pipeline: publishes built events downstream.

    The only production sink publishes through the **existing EventBus**; the
    contract is deliberately narrow so processing can never bypass the Event
    System. Sinks are opened before use and closed after.
    """

    @abstractmethod
    def open(self) -> None:
        """Prepare the sink (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def publish(self, event: Event) -> None:
        """Publish one built event downstream."""
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        """Flush and release the sink (idempotent)."""
        raise NotImplementedError


_TIn = TypeVar("_TIn")
_TOut = TypeVar("_TOut")


class PipelineStage(ABC, Generic[_TIn, _TOut]):
    """
    A single, replaceable transformation stage.

    Every stage maps one typed input to one typed output; composing stages with
    matching types yields the full pipeline. Keeping the unit this small is what
    lets any stage (decode, detect, track, build) be swapped independently.
    """

    @abstractmethod
    def process(self, item: _TIn) -> _TOut:
        """Transform ``item`` into this stage's output."""
        raise NotImplementedError

    @property
    def name(self) -> str:
        """A short stage name (defaults to the class name)."""
        return type(self).__name__


class FrameDecoder(PipelineStage[Frame, Frame]):
    """Normalises/decodes a raw source frame into a pipeline-ready frame."""


class Detector(PipelineStage[Frame, DetectionResult]):
    """
    Detects objects in a frame.

    This is the extension seam for real inference back-ends: a YOLO, TensorRT,
    OpenVINO, or ONNX Runtime detector is a new :class:`Detector` implementation
    dropped into the pipeline, with no change to the surrounding stages.
    """


class Tracker(PipelineStage[DetectionResult, TrackingResult]):
    """Associates detections with persistent track identities across frames."""


class EventBuilder(PipelineStage[TrackingResult, "Sequence[Event]"]):
    """Turns tracked objects into domain events for the bus."""


class DetectionPipeline(ABC):
    """
    The composed detect→track→build pipeline for a single frame.

    A pipeline turns one :class:`Frame` into zero or more :class:`~event.Event`
    objects. It says nothing about *where* those events go — the runtime hands
    them to a :class:`FrameSink` — so the pipeline stays a pure transformation.
    """

    @abstractmethod
    def process(self, frame: Frame) -> Sequence[Event]:
        """Run the frame through every stage and return the built events."""
        raise NotImplementedError


# ── Runtime interfaces ──────────────────────────────────────────────────────
class CameraProcessor(ABC):
    """
    The running pipeline for exactly one camera/job.

    A processor pulls frames from its :class:`FrameSource`, runs each through its
    :class:`DetectionPipeline`, and publishes the results through its
    :class:`FrameSink`. :meth:`run` blocks until the source is exhausted or
    :meth:`stop` is called; the other controls are safe to call from another
    thread. :meth:`session` exposes an immutable live snapshot.
    """

    @abstractmethod
    def run(self) -> None:
        """Execute the processing loop until stopped or the source is exhausted."""
        raise NotImplementedError

    @abstractmethod
    def pause(self) -> None:
        """Temporarily suspend frame consumption (resumable)."""
        raise NotImplementedError

    @abstractmethod
    def resume(self) -> None:
        """Resume a paused processor."""
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        """Request the loop to stop at the next opportunity."""
        raise NotImplementedError

    @abstractmethod
    def session(self) -> ProcessingSession:
        """Return an immutable snapshot of the current run."""
        raise NotImplementedError


class ProcessingEngine(ABC):
    """
    Manages the lifecycle of many :class:`CameraProcessor` instances.

    The engine is the runtime's single owner of live processing: it starts,
    stops, restarts, pauses, and resumes jobs, and reports their live
    :class:`~processing.domain.ProcessingSession` / health. It publishes
    exclusively through the Event System it was given and never persists domain
    state itself (that is the service's job).
    """

    @abstractmethod
    def start(self, job: ProcessingJob, camera: Camera) -> None:
        """Begin executing ``job`` against ``camera`` (idempotent per job)."""
        raise NotImplementedError

    @abstractmethod
    def stop(self, job_id: UUID) -> None:
        """Stop the live run for ``job_id`` (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def restart(self, job: ProcessingJob, camera: Camera) -> None:
        """Stop any live run and start a fresh one for ``job``."""
        raise NotImplementedError

    @abstractmethod
    def pause(self, job_id: UUID) -> None:
        """Pause the live run for ``job_id`` (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def resume(self, job_id: UUID) -> None:
        """Resume the live run for ``job_id`` (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def status(self, job_id: UUID) -> ProcessingSession | None:
        """Return the live session for ``job_id``, or ``None`` if not live."""
        raise NotImplementedError

    @abstractmethod
    def health(self, job_id: UUID) -> ProcessingHealth | None:
        """Return the live health for ``job_id``, or ``None`` if not live."""
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        """Stop every live run and release runtime resources."""
        raise NotImplementedError


# ── Persistence interfaces ──────────────────────────────────────────────────
class ProcessingJobRepository(ABC):
    """Persists and retrieves the :class:`ProcessingJob` aggregate."""

    @abstractmethod
    def add(self, job: ProcessingJob) -> None:
        """Persist a new job."""
        raise NotImplementedError

    @abstractmethod
    def get(self, job_id: UUID) -> ProcessingJob | None:
        """Return the job with ``job_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def get_by_name(self, project_id: UUID, name: str) -> ProcessingJob | None:
        """Return the job named ``name`` in ``project_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def exists_by_name(self, project_id: UUID, name: str) -> bool:
        """Return whether ``name`` is taken within ``project_id``."""
        raise NotImplementedError

    @abstractmethod
    def update(self, job: ProcessingJob) -> None:
        """Persist mutations to an existing job."""
        raise NotImplementedError

    @abstractmethod
    def remove(self, job_id: UUID) -> None:
        """Delete the job with ``job_id`` (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def list_for_project(self, project_id: UUID) -> list[ProcessingJob]:
        """Return every job belonging to ``project_id``."""
        raise NotImplementedError

    @abstractmethod
    def list_for_camera(self, camera_id: UUID) -> list[ProcessingJob]:
        """Return every job attached to ``camera_id``."""
        raise NotImplementedError


class ProcessingStateStore(ABC):
    """
    Lets the runtime persist a terminal state change it observes on its own.

    A live run can finish (``COMPLETED``) or fault (``ERROR``) without any REST
    call; when it does, the engine notifies this store so the persisted job
    record catches up. Implementations open their own unit of work, since they
    run outside any request. Kept separate from
    :class:`ProcessingJobRepository` so the engine depends only on this tiny
    write-back seam, not on the full repository.
    """

    @abstractmethod
    def record_state(
        self, job_id: UUID, state: ProcessingState, detail: str | None = None
    ) -> None:
        """Persist that ``job_id`` has entered ``state`` (with optional detail)."""
        raise NotImplementedError
