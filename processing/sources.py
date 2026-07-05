"""
processing/sources.py
---------------------
Placeholder :class:`~processing.ports.FrameSource` adapters and the factory that
selects one for a camera.

The milestone requires the *framework* for RTSP, USB, and video-file sources
(with HTTP and WebRTC noted as future work) — not real capture. Each adapter
therefore yields deterministic, dependency-free synthetic frames so the pipeline
runs end to end without OpenCV/FFmpeg. A live source drops in later by
implementing :class:`~processing.ports.FrameSource`; the factory then maps the
camera type to it with no change to the runtime.

Finiteness models reality: a *continuous* profile (RTSP/USB live stream) yields
frames until stopped, while a non-continuous profile (``offline_batch`` over a
file) yields a bounded number and then reports end-of-stream so the run
naturally completes.
"""

from __future__ import annotations

from datetime import datetime, timezone

from cameras.domain import Camera, CameraType

from processing.domain import ProcessingProfile
from processing.ports import Frame, FrameSource

__all__ = [
    "PlaceholderFrameSource",
    "RtspFrameSource",
    "UsbFrameSource",
    "VideoFileFrameSource",
    "build_frame_source",
    "DEFAULT_BATCH_FRAMES",
]

#: How many frames a non-continuous (batch) placeholder source yields before it
#: reports end-of-stream, unless overridden via ``profile.metadata['max_frames']``.
DEFAULT_BATCH_FRAMES = 10


class PlaceholderFrameSource(FrameSource):
    """
    A deterministic, in-memory frame source used across every camera type.

    It emits blank :class:`~processing.ports.Frame` objects with monotonically
    increasing indices. When ``max_frames`` is ``None`` it is treated as an
    unbounded live stream; otherwise it reports end-of-stream (returns ``None``)
    after ``max_frames`` frames.

    Args:
        descriptor: A short label identifying the underlying source.
        width: Frame width in pixels.
        height: Frame height in pixels.
        max_frames: Number of frames to emit, or ``None`` for unbounded.
    """

    def __init__(
        self,
        *,
        descriptor: str,
        width: int = 1920,
        height: int = 1080,
        max_frames: int | None = None,
    ) -> None:
        if max_frames is not None and max_frames < 0:
            raise ValueError("max_frames must not be negative")
        self._descriptor = descriptor
        self._width = width
        self._height = height
        self._max_frames = max_frames
        self._index = 0
        self._open = False

    def open(self) -> None:
        self._open = True

    def read(self) -> Frame | None:
        if not self._open:
            raise RuntimeError("frame source must be opened before reading")
        if self._max_frames is not None and self._index >= self._max_frames:
            return None
        frame = Frame(
            index=self._index,
            timestamp=datetime.now(timezone.utc),
            width=self._width,
            height=self._height,
            data=None,
        )
        self._index += 1
        return frame

    def close(self) -> None:
        self._open = False

    @property
    def descriptor(self) -> str:
        return self._descriptor


class RtspFrameSource(PlaceholderFrameSource):
    """Placeholder for an RTSP network stream (continuous by default)."""


class UsbFrameSource(PlaceholderFrameSource):
    """Placeholder for a USB capture device (continuous by default)."""


class VideoFileFrameSource(PlaceholderFrameSource):
    """Placeholder for a video file (naturally finite)."""


#: Maps a camera type to the placeholder source adapter that models it.
_SOURCE_BY_TYPE: dict[CameraType, type[PlaceholderFrameSource]] = {
    CameraType.RTSP: RtspFrameSource,
    CameraType.USB: UsbFrameSource,
    CameraType.VIDEO_FILE: VideoFileFrameSource,
}


def _resolve_max_frames(profile: ProcessingProfile) -> int | None:
    """Return the frame budget for ``profile`` (``None`` when continuous)."""
    if profile.continuous:
        return None
    override = profile.metadata.get("max_frames")
    if isinstance(override, int) and override >= 0:
        return override
    return DEFAULT_BATCH_FRAMES


def build_frame_source(camera: Camera, profile: ProcessingProfile) -> FrameSource:
    """
    Build the placeholder :class:`~processing.ports.FrameSource` for a camera.

    Args:
        camera: The camera whose type, URL, and resolution shape the source.
        profile: The processing profile; its ``continuous`` flag decides whether
            the source is an unbounded stream or a finite batch.

    Returns:
        An unopened placeholder source of the class matching the camera type.
    """
    source_cls = _SOURCE_BY_TYPE[camera.type]
    resolution = camera.settings.resolution
    return source_cls(
        descriptor=f"{camera.type.value}:{camera.stream_url}",
        width=resolution.width,
        height=resolution.height,
        max_frames=_resolve_max_frames(profile),
    )
