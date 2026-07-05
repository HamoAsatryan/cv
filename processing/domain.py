"""
processing/domain.py
--------------------
The Processing Pipeline context's framework-free domain: the
:class:`ProcessingJob` aggregate, the :class:`ProcessingProfile` value object and
its named presets, the runtime :class:`ProcessingSession` and
:class:`ProcessingHealth` snapshots, and the enumerations that describe a job's
:class:`ProcessingState`, its profile (:class:`ProfileName`), and its health
classification (:class:`HealthState`).

A :class:`ProcessingJob` is the *desired, persisted* processing of exactly one
:class:`~cameras.domain.Camera`. Like the Camera aggregate it mirrors, the job is
a frozen dataclass whose lifecycle methods return **new** instances (never
mutating in place), so the domain stays pure, deterministic, and trivially
unit-testable — no threads, no I/O, no framework.

The live execution of a job (frames pulled from a source, run through the
detection pipeline, published to the event bus) is owned by the runtime
:class:`~processing.ports.ProcessingEngine`; the immutable
:class:`ProcessingSession` is the snapshot that runtime exposes back to callers.
The job record stores only the last-known operational state, exactly as the
Camera record stores its status without owning a real stream.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

__all__ = [
    "ProcessingState",
    "ProfileName",
    "HealthState",
    "ProcessingProfile",
    "ProcessingJob",
    "ProcessingSession",
    "ProcessingHealth",
    "classify_health",
]


class ProcessingState(str, Enum):
    """
    The operational (runtime) state of a :class:`ProcessingJob`.

    The lifecycle is a small, explicit state machine::

        PENDING ──start──▶ RUNNING ──pause──▶ PAUSED
           ▲                 │  ▲                │
           │           stop  │  └──── resume ────┘
           │                 ▼
           └── (create)    STOPPED ◀── stop ── (RUNNING/PAUSED/ERROR)
                             │
        RUNNING ──complete─▶ COMPLETED     (source exhausted, e.g. offline_batch)
        any active ──fault─▶ ERROR

    ``restart`` is a stop-then-start and is legal from any state; it always
    yields ``RUNNING``.

    * ``PENDING`` — created, never started.
    * ``RUNNING`` — actively pulling frames and publishing events.
    * ``PAUSED`` — temporarily halted; frame consumption suspended, resumable.
    * ``STOPPED`` — deliberately halted; may be started again.
    * ``COMPLETED`` — the frame source was exhausted (a finite/batch run).
    * ``ERROR`` — a fault was recorded (see ``last_error``).
    """

    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    COMPLETED = "completed"
    ERROR = "error"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value

    @property
    def is_active(self) -> bool:
        """Whether the job is live (running or paused)."""
        return self in (ProcessingState.RUNNING, ProcessingState.PAUSED)

    @property
    def is_terminal(self) -> bool:
        """Whether the state is a resting (non-live) state."""
        return self in (
            ProcessingState.STOPPED,
            ProcessingState.COMPLETED,
            ProcessingState.ERROR,
            ProcessingState.PENDING,
        )


class ProfileName(str, Enum):
    """
    The named, configurable processing profiles.

    Profiles trade latency for accuracy/throughput; each maps to a preset
    :class:`ProcessingProfile`. The set is open for extension: a new profile is
    a new member plus a preset, with no change to code that switches on it.
    """

    REALTIME = "realtime"
    HIGH_ACCURACY = "high_accuracy"
    LOW_LATENCY = "low_latency"
    OFFLINE_BATCH = "offline_batch"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class HealthState(str, Enum):
    """
    The health classification returned by a processing health check.

    * ``HEALTHY`` — running and making progress.
    * ``DEGRADED`` — paused, or stopped/completed but otherwise fine.
    * ``UNHEALTHY`` — in an error state.
    * ``UNKNOWN`` — never started (pending).
    """

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


@dataclass(frozen=True, slots=True)
class ProcessingProfile:
    """
    A configurable processing profile: the tuning knobs of one job's pipeline.

    Attributes:
        name: The :class:`ProfileName` this profile realises.
        target_fps: Target frames per second to pull from the source. ``0``
            means "as fast as the source yields" (used by ``offline_batch``).
        detection_interval: Run the detector every *n*-th frame (``1`` = every
            frame). Higher values trade recall for throughput.
        max_queue_size: Bound on any buffering a runtime may place between
            stages (back-pressure hint; positive).
        batch_size: How many frames a batch-oriented runtime may group
            (positive; ``1`` for streaming profiles).
        continuous: Whether the source is treated as an unbounded live stream
            (``True``) or a finite/batch source that completes (``False``).
        metadata: Free-form, JSON-serialisable annotations.
    """

    name: ProfileName
    target_fps: int = 25
    detection_interval: int = 1
    max_queue_size: int = 16
    batch_size: int = 1
    continuous: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.target_fps < 0:
            raise ValueError("profile target_fps must not be negative")
        if self.detection_interval <= 0:
            raise ValueError("profile detection_interval must be positive")
        if self.max_queue_size <= 0:
            raise ValueError("profile max_queue_size must be positive")
        if self.batch_size <= 0:
            raise ValueError("profile batch_size must be positive")

    @property
    def frame_interval_seconds(self) -> float:
        """Delay between frame pulls implied by :attr:`target_fps` (``0`` = none)."""
        if self.target_fps <= 0:
            return 0.0
        return 1.0 / float(self.target_fps)

    # ── Named presets ─────────────────────────────────────────────────────
    @classmethod
    def realtime(cls) -> "ProcessingProfile":
        """Balanced low-latency streaming (every frame, ~25 fps)."""
        return cls(name=ProfileName.REALTIME, target_fps=25, continuous=True)

    @classmethod
    def high_accuracy(cls) -> "ProcessingProfile":
        """Accuracy-biased streaming (every frame, larger buffer, ~15 fps)."""
        return cls(
            name=ProfileName.HIGH_ACCURACY,
            target_fps=15,
            detection_interval=1,
            max_queue_size=32,
            continuous=True,
        )

    @classmethod
    def low_latency(cls) -> "ProcessingProfile":
        """Latency-biased streaming (small buffer, high fps ceiling)."""
        return cls(
            name=ProfileName.LOW_LATENCY,
            target_fps=60,
            detection_interval=1,
            max_queue_size=4,
            continuous=True,
        )

    @classmethod
    def offline_batch(cls) -> "ProcessingProfile":
        """Throughput-biased finite run (no pacing, batched, completes)."""
        return cls(
            name=ProfileName.OFFLINE_BATCH,
            target_fps=0,
            detection_interval=1,
            max_queue_size=64,
            batch_size=8,
            continuous=False,
        )

    @classmethod
    def for_name(cls, name: ProfileName) -> "ProcessingProfile":
        """Return the preset :class:`ProcessingProfile` for ``name``."""
        presets = {
            ProfileName.REALTIME: cls.realtime,
            ProfileName.HIGH_ACCURACY: cls.high_accuracy,
            ProfileName.LOW_LATENCY: cls.low_latency,
            ProfileName.OFFLINE_BATCH: cls.offline_batch,
        }
        return presets[name]()

    def to_dict(self) -> dict[str, Any]:
        """Project onto a JSON-serialisable mapping."""
        return {
            "name": self.name.value,
            "target_fps": self.target_fps,
            "detection_interval": self.detection_interval,
            "max_queue_size": self.max_queue_size,
            "batch_size": self.batch_size,
            "continuous": self.continuous,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProcessingProfile":
        """Rebuild from a mapping produced by :meth:`to_dict`."""
        return cls(
            name=ProfileName(data["name"]),
            target_fps=int(data.get("target_fps", 25)),
            detection_interval=int(data.get("detection_interval", 1)),
            max_queue_size=int(data.get("max_queue_size", 16)),
            batch_size=int(data.get("batch_size", 1)),
            continuous=bool(data.get("continuous", True)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class ProcessingSession:
    """
    An immutable snapshot of one live execution of a :class:`ProcessingJob`.

    Produced by the runtime :class:`~processing.ports.ProcessingEngine`; it is
    the read-model of "how is this job running right now?".

    Attributes:
        job_id: The job this session executes.
        session_id: Unique id of this particular run.
        state: The job's runtime state at snapshot time.
        started_at: When this run began (``None`` before the first frame).
        frames_processed: Total frames pulled and processed so far.
        events_published: Total events published to the bus so far.
        last_frame_at: When the most recent frame was processed.
        last_error: The most recent error message, if any.
    """

    job_id: UUID
    session_id: UUID
    state: ProcessingState
    started_at: datetime | None = None
    frames_processed: int = 0
    events_published: int = 0
    last_frame_at: datetime | None = None
    last_error: str | None = None


@dataclass(frozen=True, slots=True)
class ProcessingHealth:
    """
    An immutable health snapshot produced by a processing health check.

    Attributes:
        job_id: The job the snapshot describes.
        state: The operational state at check time.
        health: The derived health classification.
        detail: A short human-readable explanation.
        checked_at: UTC time the check was performed.
        frames_processed: Frames processed by the live run (``0`` if not live).
        events_published: Events published by the live run (``0`` if not live).
        last_error: The most recent error message, if any.
    """

    job_id: UUID
    state: ProcessingState
    health: HealthState
    detail: str
    checked_at: datetime
    frames_processed: int = 0
    events_published: int = 0
    last_error: str | None = None

    @property
    def is_healthy(self) -> bool:
        """Whether the job is in the fully-healthy state."""
        return self.health is HealthState.HEALTHY


@dataclass(frozen=True, slots=True)
class ProcessingJob:
    """
    The processing-job aggregate: the desired processing of one camera.

    Lifecycle methods return copies rather than mutating, so a job is a value
    with a well-defined state machine (see :class:`ProcessingState`). The record
    persists only the last-known operational state; the live run is owned by the
    :class:`~processing.ports.ProcessingEngine`.

    Attributes:
        job_id: Stable unique identity (UUID).
        camera_id: The single camera this job processes.
        project_id: The owning project's id (inherited from the camera), used
            for authorization scoping and listing.
        name: Human-readable display name, unique within the project.
        profile: The :class:`ProcessingProfile` tuning this job's pipeline.
        state: The current :class:`ProcessingState`.
        last_error: The most recent error message, if any.
        last_started_at: UTC time the job last entered ``RUNNING``.
        created_at: UTC creation timestamp.
        updated_at: UTC timestamp of the last mutation.
    """

    job_id: UUID
    camera_id: UUID
    project_id: UUID
    name: str
    profile: ProcessingProfile
    state: ProcessingState = ProcessingState.PENDING
    last_error: str | None = None
    last_started_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.min)
    updated_at: datetime = field(default_factory=lambda: datetime.min)

    # ── Derived, pipeline-facing identity ─────────────────────────────────
    @property
    def event_source(self) -> str:
        """
        The stable ``source`` stamped on every event this job publishes.

        Mirrors :attr:`cameras.domain.Camera.event_source` so events produced by
        a job are attributable back to its camera without a schema change.
        """
        return f"camera:{self.camera_id}"

    @property
    def is_active(self) -> bool:
        """Whether the job is currently running or paused."""
        return self.state.is_active

    # ── Configuration mutations ───────────────────────────────────────────
    def rename(self, name: str, *, now: datetime) -> "ProcessingJob":
        """Return a copy with a new display ``name``."""
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("processing job name must not be empty")
        return replace(self, name=cleaned, updated_at=now)

    def with_profile(
        self, profile: ProcessingProfile, *, now: datetime
    ) -> "ProcessingJob":
        """Return a copy whose profile is replaced (only when not active)."""
        from processing.errors import ProcessingStateError

        if self.state.is_active:
            raise ProcessingStateError(
                "cannot reconfigure the profile of an active job; stop it first"
            )
        return replace(self, profile=profile, updated_at=now)

    # ── Lifecycle transitions ─────────────────────────────────────────────
    def start(self, *, now: datetime) -> "ProcessingJob":
        """
        Return a running copy.

        Raises:
            ProcessingStateError: The job is already running or paused (use
                :meth:`restart` to force a fresh run).
        """
        from processing.errors import ProcessingStateError

        if self.state.is_active:
            raise ProcessingStateError(
                "job is already active; stop it or restart it instead"
            )
        return replace(
            self,
            state=ProcessingState.RUNNING,
            last_error=None,
            last_started_at=now,
            updated_at=now,
        )

    def stop(self, *, now: datetime) -> "ProcessingJob":
        """
        Return a stopped copy.

        Idempotent when already ``STOPPED``.

        Raises:
            ProcessingStateError: The job was never started (``PENDING``).
        """
        from processing.errors import ProcessingStateError

        if self.state is ProcessingState.STOPPED:
            return self
        if self.state is ProcessingState.PENDING:
            raise ProcessingStateError("job has not been started")
        return replace(self, state=ProcessingState.STOPPED, updated_at=now)

    def restart(self, *, now: datetime) -> "ProcessingJob":
        """Return a freshly-running copy (stop → start), legal from any state."""
        return replace(
            self,
            state=ProcessingState.RUNNING,
            last_error=None,
            last_started_at=now,
            updated_at=now,
        )

    def pause(self, *, now: datetime) -> "ProcessingJob":
        """
        Return a paused copy.

        Raises:
            ProcessingStateError: The job is not currently running.
        """
        from processing.errors import ProcessingStateError

        if self.state is not ProcessingState.RUNNING:
            raise ProcessingStateError("only a running job can be paused")
        return replace(self, state=ProcessingState.PAUSED, updated_at=now)

    def resume(self, *, now: datetime) -> "ProcessingJob":
        """
        Return a running copy from a paused one.

        Raises:
            ProcessingStateError: The job is not currently paused.
        """
        from processing.errors import ProcessingStateError

        if self.state is not ProcessingState.PAUSED:
            raise ProcessingStateError("only a paused job can be resumed")
        return replace(self, state=ProcessingState.RUNNING, updated_at=now)

    def mark_completed(self, *, now: datetime) -> "ProcessingJob":
        """Return a copy in the ``COMPLETED`` state (source exhausted)."""
        return replace(self, state=ProcessingState.COMPLETED, updated_at=now)

    def mark_error(self, message: str, *, now: datetime) -> "ProcessingJob":
        """Return a copy in the ``ERROR`` state carrying ``message``."""
        return replace(
            self, state=ProcessingState.ERROR, last_error=message, updated_at=now
        )


def classify_health(
    state: ProcessingState, last_error: str | None
) -> tuple[HealthState, str]:
    """
    Map an operational :class:`ProcessingState` onto a health classification.

    A single, shared function so the service and the runtime engine agree on
    exactly what "healthy" means for a job.
    """
    if state is ProcessingState.RUNNING:
        return HealthState.HEALTHY, "job is running"
    if state is ProcessingState.PAUSED:
        return HealthState.DEGRADED, "job is paused"
    if state is ProcessingState.ERROR:
        return HealthState.UNHEALTHY, last_error or "job is in an error state"
    if state is ProcessingState.COMPLETED:
        return HealthState.DEGRADED, "job has completed"
    if state is ProcessingState.STOPPED:
        return HealthState.DEGRADED, "job is stopped"
    return HealthState.UNKNOWN, "job has not been started"
