"""
cameras/domain.py
-----------------
The Cameras context's framework-free domain: the :class:`Camera` aggregate, its
supporting value objects (:class:`CameraSettings`, :class:`Resolution`,
:class:`ReconnectPolicy`), the :class:`CameraHealth` snapshot, and the
enumerations that describe a camera's kind (:class:`CameraType`), operational
state (:class:`CameraStatus`), and health (:class:`HealthState`).

A camera is a *physical video source* that produces events through the existing
processing pipeline. Each camera belongs to exactly one project. The aggregate
is a frozen dataclass whose lifecycle methods return **new** instances (never
mutating in place), mirroring the Projects/Organizations aggregates, so the
domain stays pure, deterministic, and trivially unit-testable — no persistence,
no framework, no I/O.

Future compatibility
--------------------
The aggregate deliberately carries everything a future Processing Pipeline,
Realtime Analytics reader, WebSocket gateway, or Notification service needs to
attach to a source without a redesign: a stable :attr:`camera_id`, a
pipeline-friendly :attr:`event_source` identifier, the :attr:`stream_url` and
:attr:`type` to open the stream, and the tuning :class:`CameraSettings`
(resolution, FPS, reconnect policy, timeout). None of those subsystems are
implemented here — the model is simply shaped so they can be, later.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

__all__ = [
    "CameraType",
    "CameraStatus",
    "HealthState",
    "Resolution",
    "ReconnectPolicy",
    "CameraSettings",
    "CameraHealth",
    "Camera",
]


class CameraType(str, Enum):
    """
    The kind of physical video source a camera represents.

    The set is intentionally small but *open for extension*: a future adapter
    (an ONVIF camera, an HTTP/MJPEG source, a cloud stream) is added as a new
    member here and wired in the infrastructure layer, without changing any
    existing code that switches on the value.
    """

    RTSP = "rtsp"
    VIDEO_FILE = "video_file"
    USB = "usb"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class CameraStatus(str, Enum):
    """
    A camera's operational (runtime) state.

    * ``DISABLED`` — administratively disabled; may not stream until enabled.
    * ``STOPPED`` — enabled but not currently streaming.
    * ``RUNNING`` — actively streaming into the processing pipeline.
    * ``ERROR`` — a stream/connection fault was recorded (see ``last_error``).
    """

    DISABLED = "disabled"
    STOPPED = "stopped"
    RUNNING = "running"
    ERROR = "error"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class HealthState(str, Enum):
    """
    The health classification returned by a health check.

    * ``HEALTHY`` — running and reachable.
    * ``DEGRADED`` — enabled and idle (stopped), operating but not streaming.
    * ``UNHEALTHY`` — in an error state.
    * ``UNKNOWN`` — disabled, so health cannot be asserted.
    """

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


@dataclass(frozen=True, slots=True)
class Resolution:
    """
    A capture resolution in pixels.

    Attributes:
        width: Frame width in pixels (positive).
        height: Frame height in pixels (positive).
    """

    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("resolution width and height must be positive")

    def to_dict(self) -> dict[str, int]:
        """Project onto a JSON-serialisable mapping."""
        return {"width": self.width, "height": self.height}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Resolution":
        """Rebuild from a mapping produced by :meth:`to_dict`."""
        return cls(width=int(data["width"]), height=int(data["height"]))

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.width}x{self.height}"


@dataclass(frozen=True, slots=True)
class ReconnectPolicy:
    """
    How a source should be re-opened after a dropped connection.

    Consumed by a future Processing Pipeline; modelled now so cameras can be
    configured up front.

    Attributes:
        enabled: Whether automatic reconnection is attempted at all.
        max_retries: Maximum reconnect attempts (``0`` means unlimited).
        backoff_seconds: Delay between attempts, in seconds (positive).
    """

    enabled: bool = True
    max_retries: int = 3
    backoff_seconds: float = 2.0

    def __post_init__(self) -> None:
        if self.max_retries < 0:
            raise ValueError("reconnect max_retries must not be negative")
        if self.backoff_seconds <= 0:
            raise ValueError("reconnect backoff_seconds must be positive")

    def to_dict(self) -> dict[str, Any]:
        """Project onto a JSON-serialisable mapping."""
        return {
            "enabled": self.enabled,
            "max_retries": self.max_retries,
            "backoff_seconds": self.backoff_seconds,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReconnectPolicy":
        """Rebuild from a mapping produced by :meth:`to_dict`."""
        return cls(
            enabled=bool(data.get("enabled", True)),
            max_retries=int(data.get("max_retries", 3)),
            backoff_seconds=float(data.get("backoff_seconds", 2.0)),
        )


@dataclass(frozen=True, slots=True)
class CameraSettings:
    """
    The tuning parameters of a camera (everything but its identity/URL/type).

    Attributes:
        resolution: The desired capture resolution.
        fps: Target frames per second (positive).
        reconnect: The reconnect policy for dropped streams.
        timeout_seconds: Connection/read timeout in seconds (positive).
        metadata: A free-form, JSON-serialisable bag for deployment-specific
            annotations (location, lens, owner team, …).
    """

    resolution: Resolution = field(default_factory=lambda: Resolution(1920, 1080))
    fps: int = 25
    reconnect: ReconnectPolicy = field(default_factory=ReconnectPolicy)
    timeout_seconds: float = 10.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.fps <= 0:
            raise ValueError("camera fps must be positive")
        if self.timeout_seconds <= 0:
            raise ValueError("camera timeout_seconds must be positive")

    def to_dict(self) -> dict[str, Any]:
        """Project the whole settings document onto a JSON-serialisable mapping."""
        return {
            "resolution": self.resolution.to_dict(),
            "fps": self.fps,
            "reconnect": self.reconnect.to_dict(),
            "timeout_seconds": self.timeout_seconds,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CameraSettings":
        """Rebuild a settings document from a mapping produced by :meth:`to_dict`."""
        resolution = data.get("resolution")
        reconnect = data.get("reconnect")
        return cls(
            resolution=(
                Resolution.from_dict(resolution)
                if isinstance(resolution, dict)
                else Resolution(1920, 1080)
            ),
            fps=int(data.get("fps", 25)),
            reconnect=(
                ReconnectPolicy.from_dict(reconnect)
                if isinstance(reconnect, dict)
                else ReconnectPolicy()
            ),
            timeout_seconds=float(data.get("timeout_seconds", 10.0)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class CameraHealth:
    """
    An immutable health snapshot produced by a health check.

    Attributes:
        camera_id: The camera the snapshot describes.
        status: The operational status at check time.
        state: The derived health classification.
        detail: A short human-readable explanation.
        checked_at: UTC time the check was performed.
        last_started_at: UTC time the camera last transitioned to ``RUNNING``.
        last_error: The most recent error message, if any.
    """

    camera_id: UUID
    status: CameraStatus
    state: HealthState
    detail: str
    checked_at: datetime
    last_started_at: datetime | None = None
    last_error: str | None = None

    @property
    def is_healthy(self) -> bool:
        """Whether the camera is in the fully-healthy state."""
        return self.state is HealthState.HEALTHY


def _validate_stream_url(camera_type: CameraType, stream_url: str) -> str:
    """
    Return a normalised, validated stream URL for ``camera_type``.

    RTSP sources must carry an ``rtsp://`` scheme; every type requires a
    non-empty value. Raises ``ValueError`` (mapped to ``422`` by the API) so an
    invalid source is never persisted.
    """
    normalised = stream_url.strip()
    if not normalised:
        raise ValueError("camera stream_url must not be empty")
    if camera_type is CameraType.RTSP and not normalised.lower().startswith("rtsp://"):
        raise ValueError("an RTSP camera's stream_url must start with 'rtsp://'")
    return normalised


@dataclass(frozen=True, slots=True)
class Camera:
    """
    The camera aggregate: a physical video source owned by one project.

    Lifecycle methods return copies rather than mutating, so a camera is a value
    with a well-defined state machine::

        DISABLED ──enable──▶ STOPPED ──start──▶ RUNNING
           ▲                   ▲   │               │
           └──── disable ──────┴───┴──── stop ─────┘
                                   restart: STOPPED/RUNNING/ERROR ▶ RUNNING

    Attributes:
        camera_id: Stable unique identity (UUID).
        project_id: The owning project's id.
        name: Human-readable display name, unique within the project.
        stream_url: The source URL/path/index used to open the stream.
        type: The :class:`CameraType` of the source.
        status: The current :class:`CameraStatus`.
        settings: The tuning :class:`CameraSettings`.
        last_error: The most recent error message, if any.
        last_started_at: UTC time the camera last entered ``RUNNING``.
        created_at: UTC creation timestamp.
        updated_at: UTC timestamp of the last mutation.
    """

    camera_id: UUID
    project_id: UUID
    name: str
    stream_url: str
    type: CameraType
    status: CameraStatus = CameraStatus.STOPPED
    settings: CameraSettings = field(default_factory=CameraSettings)
    last_error: str | None = None
    last_started_at: datetime | None = None
    created_at: datetime = field(default_factory=lambda: datetime.min)
    updated_at: datetime = field(default_factory=lambda: datetime.min)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "stream_url", _validate_stream_url(self.type, self.stream_url)
        )

    # ── Derived, pipeline-facing identity ─────────────────────────────────
    @property
    def event_source(self) -> str:
        """
        A stable source identifier for pipeline/event correlation.

        The processing pipeline stamps every event it produces with a
        ``source``; a camera's :attr:`event_source` is that stable key, so
        future realtime analytics and notifications can be attributed back to
        this camera without a schema change.
        """
        return f"camera:{self.camera_id}"

    @property
    def is_enabled(self) -> bool:
        """Whether the camera is administratively enabled (not ``DISABLED``)."""
        return self.status is not CameraStatus.DISABLED

    @property
    def is_running(self) -> bool:
        """Whether the camera is currently streaming."""
        return self.status is CameraStatus.RUNNING

    # ── Configuration mutations ───────────────────────────────────────────
    def rename(self, name: str, *, now: datetime) -> "Camera":
        """Return a copy with a new display ``name``."""
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("camera name must not be empty")
        return replace(self, name=cleaned, updated_at=now)

    def with_stream(
        self, *, stream_url: str, type: CameraType | None = None, now: datetime
    ) -> "Camera":
        """Return a copy pointing at a new stream URL (and optionally type)."""
        new_type = type if type is not None else self.type
        return replace(
            self,
            type=new_type,
            stream_url=_validate_stream_url(new_type, stream_url),
            updated_at=now,
        )

    def with_settings(
        self, settings: CameraSettings, *, now: datetime
    ) -> "Camera":
        """Return a copy whose tuning settings are replaced."""
        return replace(self, settings=settings, updated_at=now)

    # ── Lifecycle transitions ─────────────────────────────────────────────
    def enable(self, *, now: datetime) -> "Camera":
        """Return an enabled copy (``DISABLED`` → ``STOPPED``; else unchanged)."""
        if self.status is CameraStatus.DISABLED:
            return replace(self, status=CameraStatus.STOPPED, updated_at=now)
        return self

    def disable(self, *, now: datetime) -> "Camera":
        """Return a disabled copy, stopping the stream if it was running."""
        if self.status is CameraStatus.DISABLED:
            return self
        return replace(self, status=CameraStatus.DISABLED, updated_at=now)

    def start(self, *, now: datetime) -> "Camera":
        """
        Return a running copy.

        Raises:
            CameraStateError: The camera is disabled and cannot be started.
        """
        from cameras.errors import CameraStateError

        if self.status is CameraStatus.DISABLED:
            raise CameraStateError("a disabled camera must be enabled before starting")
        return replace(
            self,
            status=CameraStatus.RUNNING,
            last_error=None,
            last_started_at=now,
            updated_at=now,
        )

    def stop(self, *, now: datetime) -> "Camera":
        """
        Return a stopped copy.

        Raises:
            CameraStateError: The camera is disabled (enable it first).
        """
        from cameras.errors import CameraStateError

        if self.status is CameraStatus.DISABLED:
            raise CameraStateError("a disabled camera cannot be stopped")
        return replace(self, status=CameraStatus.STOPPED, updated_at=now)

    def restart(self, *, now: datetime) -> "Camera":
        """
        Return a freshly-running copy (stop → start).

        Raises:
            CameraStateError: The camera is disabled and cannot be restarted.
        """
        return self.start(now=now)

    def mark_error(self, message: str, *, now: datetime) -> "Camera":
        """Return a copy in the ``ERROR`` state carrying ``message``."""
        return replace(
            self, status=CameraStatus.ERROR, last_error=message, updated_at=now
        )
