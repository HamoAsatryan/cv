"""
processing/cv/frame_sources.py
------------------------------
Real :class:`~processing.ports.FrameSource` adapters backed by OpenCV's
``cv2.VideoCapture``, replacing the placeholder sources for live capture.

Three concrete profiles map onto the three :class:`~cameras.domain.CameraType`
values — :class:`RtspFrameSource`, :class:`UsbFrameSource`, and
:class:`VideoFileFrameSource` — and :func:`build_cv_frame_source` selects one for
a camera exactly the way the frozen ``processing.sources.build_frame_source``
selects a placeholder. FFmpeg is used as the capture backend for RTSP and file
sources (robust demuxing/decoding); USB devices use the platform-default backend.

Design notes
------------
* **Lazy OpenCV import.** ``cv2`` is imported only inside :meth:`open`, so this
  module (and any pipeline built from it) imports with no heavy dependency
  present; a missing OpenCV surfaces as a typed
  :class:`~processing.cv.errors.DependencyMissingError` at open time.
* **Injectable capture.** A pre-opened capture-like object may be supplied,
  which lets the read loop and :class:`~processing.ports.Frame` construction be
  unit-tested deterministically without OpenCV or a real device.
* **Finiteness models reality.** A continuous profile streams until stopped; a
  finite (batch) profile stops after ``max_frames`` frames, so an offline run
  over a file completes naturally — identical semantics to the placeholders.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from cameras.domain import Camera, CameraType

from processing.cv.errors import DependencyMissingError, FrameSourceError
from processing.domain import ProcessingProfile
from processing.ports import Frame, FrameSource

__all__ = [
    "CaptureBackend",
    "VideoCapture",
    "OpenCVFrameSource",
    "RtspFrameSource",
    "UsbFrameSource",
    "VideoFileFrameSource",
    "build_cv_frame_source",
    "DEFAULT_BATCH_FRAMES",
]

#: How many frames a finite (batch) source yields before end-of-stream, unless
#: overridden via ``profile.metadata['max_frames']`` (mirrors the placeholder).
DEFAULT_BATCH_FRAMES = 300

# OpenCV ``CAP_PROP_*`` ids, hard-coded so frame metadata can be read without
# importing cv2 (their integer values are part of OpenCV's stable ABI).
_CAP_PROP_POS_MSEC = 0
_CAP_PROP_FRAME_WIDTH = 3
_CAP_PROP_FRAME_HEIGHT = 4


class CaptureBackend(str, Enum):
    """
    The OpenCV capture backend to request.

    Resolved to a ``cv2.CAP_*`` constant lazily at open time so this enum never
    needs OpenCV imported to exist.
    """

    AUTO = "auto"
    FFMPEG = "ffmpeg"
    GSTREAMER = "gstreamer"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


@runtime_checkable
class VideoCapture(Protocol):
    """
    The minimal ``cv2.VideoCapture`` surface the sources rely on.

    Declaring it as a Protocol both documents the contract and lets tests inject
    a lightweight fake capture without OpenCV present.
    """

    def isOpened(self) -> bool: ...  # noqa: N802 - mirrors the cv2 method name
    def read(self) -> tuple[bool, Any]: ...
    def get(self, prop_id: int) -> float: ...
    def release(self) -> None: ...


#: Builds a capture for a resolved target/backend (the seam OpenCV plugs into).
CaptureFactory = Callable[[Any, "CaptureBackend"], VideoCapture]


class OpenCVFrameSource(FrameSource):
    """
    A real frame source that pulls decoded frames from ``cv2.VideoCapture``.

    Args:
        target: What OpenCV opens — an RTSP URL, a file path, or a USB device
            index (int).
        descriptor: A short human-readable label for logging.
        width: Fallback frame width when the capture does not report one.
        height: Fallback frame height when the capture does not report one.
        max_frames: Emit at most this many frames then report end-of-stream;
            ``None`` streams until stopped.
        backend: The :class:`CaptureBackend` to request.
        now: Clock callable for frame timestamps (defaults to UTC ``now``).
        capture: A pre-opened capture-like object; when supplied, OpenCV is not
            imported and this object is used directly (used by tests).
        capture_factory: Overrides how a capture is built from ``target`` and
            ``backend`` (defaults to constructing a real ``cv2.VideoCapture``).
    """

    def __init__(
        self,
        *,
        target: Any,
        descriptor: str,
        width: int = 1920,
        height: int = 1080,
        max_frames: int | None = None,
        backend: CaptureBackend = CaptureBackend.AUTO,
        now: Callable[[], datetime] | None = None,
        capture: VideoCapture | None = None,
        capture_factory: CaptureFactory | None = None,
    ) -> None:
        if max_frames is not None and max_frames < 0:
            raise ValueError("max_frames must not be negative")
        self._target = target
        self._descriptor = descriptor
        self._width = width
        self._height = height
        self._max_frames = max_frames
        self._backend = backend
        self._now = now if now is not None else _utc_now
        self._capture: VideoCapture | None = capture
        self._capture_factory = capture_factory
        self._index = 0

    def open(self) -> None:
        if self._capture is None:
            factory = self._capture_factory or _default_capture_factory
            self._capture = factory(self._target, self._backend)
        if not self._capture.isOpened():
            self._capture = None
            raise FrameSourceError(f"could not open frame source: {self._descriptor}")
        self._sync_resolution(self._capture)

    def read(self) -> Frame | None:
        capture = self._capture
        if capture is None:
            raise FrameSourceError("frame source must be opened before reading")
        if self._max_frames is not None and self._index >= self._max_frames:
            return None
        ok, data = capture.read()
        if not ok or data is None:
            return None
        frame = Frame(
            index=self._index,
            timestamp=self._frame_timestamp(capture),
            width=self._width,
            height=self._height,
            data=data,
        )
        self._index += 1
        return frame

    def close(self) -> None:
        capture = self._capture
        self._capture = None
        if capture is not None:
            capture.release()

    @property
    def descriptor(self) -> str:
        return self._descriptor

    # ── Internals ─────────────────────────────────────────────────────────
    def _sync_resolution(self, capture: VideoCapture) -> None:
        """Adopt the capture's reported resolution when it is available."""
        reported_w = int(capture.get(_CAP_PROP_FRAME_WIDTH))
        reported_h = int(capture.get(_CAP_PROP_FRAME_HEIGHT))
        if reported_w > 0:
            self._width = reported_w
        if reported_h > 0:
            self._height = reported_h

    def _frame_timestamp(self, capture: VideoCapture) -> datetime:
        """Wall-clock timestamp for the frame just read."""
        return self._now()


class RtspFrameSource(OpenCVFrameSource):
    """A live RTSP network stream (FFmpeg backend, continuous by default)."""


class UsbFrameSource(OpenCVFrameSource):
    """A USB capture device addressed by integer index (continuous)."""


class VideoFileFrameSource(OpenCVFrameSource):
    """A video file decoded via FFmpeg (naturally finite)."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _import_cv2() -> Any:
    """Import OpenCV lazily, raising a typed error when it is absent."""
    try:
        import cv2  # noqa: PLC0415 - intentional lazy import of heavy dep
    except ImportError as exc:  # pragma: no cover - exercised only without cv2
        raise DependencyMissingError(
            "opencv-python", purpose="real frame capture"
        ) from exc
    return cv2


def _resolve_api_preference(cv2: Any, backend: CaptureBackend) -> int:
    """Map a :class:`CaptureBackend` onto a ``cv2.CAP_*`` api preference."""
    if backend is CaptureBackend.FFMPEG:
        pref = getattr(cv2, "CAP_FFMPEG", 0)
    elif backend is CaptureBackend.GSTREAMER:
        pref = getattr(cv2, "CAP_GSTREAMER", 0)
    else:
        pref = getattr(cv2, "CAP_ANY", 0)
    return int(pref)


def _default_capture_factory(target: Any, backend: CaptureBackend) -> VideoCapture:
    """Construct a real ``cv2.VideoCapture`` for ``target`` and ``backend``."""
    cv2 = _import_cv2()
    api_preference = _resolve_api_preference(cv2, backend)
    capture: VideoCapture = cv2.VideoCapture(target, api_preference)
    return capture


def _resolve_max_frames(profile: ProcessingProfile) -> int | None:
    """Return the frame budget for ``profile`` (``None`` when continuous)."""
    if profile.continuous:
        return None
    override = profile.metadata.get("max_frames")
    if isinstance(override, int) and override >= 0:
        return override
    return DEFAULT_BATCH_FRAMES


def _resolve_target(camera: Camera) -> Any:
    """Resolve the OpenCV open target from a camera's type and stream URL."""
    if camera.type is CameraType.USB:
        url = camera.stream_url.strip()
        return int(url) if url.lstrip("+-").isdigit() else url
    return camera.stream_url


def build_cv_frame_source(
    camera: Camera,
    profile: ProcessingProfile,
    *,
    now: Callable[[], datetime] | None = None,
    capture: VideoCapture | None = None,
    capture_factory: CaptureFactory | None = None,
) -> OpenCVFrameSource:
    """
    Build the real :class:`OpenCVFrameSource` for a camera.

    Mirrors ``processing.sources.build_frame_source`` (same signature shape and
    finiteness rules) but yields a live OpenCV-backed source. FFmpeg is used for
    RTSP and file cameras; USB devices use the platform default.

    Args:
        camera: The camera whose type, URL, and resolution shape the source.
        profile: The processing profile; ``continuous`` decides finiteness.
        now: Optional clock for frame timestamps.
        capture: Optional pre-opened capture (bypasses OpenCV; for tests).
        capture_factory: Optional capture constructor override.

    Returns:
        An unopened source of the class matching the camera type.
    """
    source_by_type: dict[CameraType, type[OpenCVFrameSource]] = {
        CameraType.RTSP: RtspFrameSource,
        CameraType.USB: UsbFrameSource,
        CameraType.VIDEO_FILE: VideoFileFrameSource,
    }
    backend_by_type = {
        CameraType.RTSP: CaptureBackend.FFMPEG,
        CameraType.USB: CaptureBackend.AUTO,
        CameraType.VIDEO_FILE: CaptureBackend.FFMPEG,
    }
    source_cls = source_by_type[camera.type]
    resolution = camera.settings.resolution
    return source_cls(
        target=_resolve_target(camera),
        descriptor=f"{camera.type.value}:{camera.stream_url}",
        width=resolution.width,
        height=resolution.height,
        max_frames=_resolve_max_frames(profile),
        backend=backend_by_type[camera.type],
        now=now,
        capture=capture,
        capture_factory=capture_factory,
    )
