"""
video_analysis/probe.py
-----------------------
An OpenCV implementation of the :class:`~video_analysis.ports.VideoMetadataProbe`
port.

It opens the stored file with ``cv2.VideoCapture`` and reads its frame count,
FPS, and resolution from the capture properties, deriving the duration. OpenCV is
imported lazily inside :meth:`probe`, so importing this module never requires the
heavy dependency; a missing OpenCV (or an unreadable file) degrades gracefully to
an all-zero :class:`~video_analysis.domain.VideoMetadata` so a probe failure never
blocks an upload.
"""

from __future__ import annotations

import logging
from typing import Any

from video_analysis.domain import VideoMetadata
from video_analysis.ports import VideoMetadataProbe

logger = logging.getLogger(__name__)

# OpenCV ``CAP_PROP_*`` ids, hard-coded so the values are documented and do not
# require importing cv2 at module import time (they are part of the stable ABI).
_CAP_PROP_FRAME_WIDTH = 3
_CAP_PROP_FRAME_HEIGHT = 4
_CAP_PROP_FPS = 5
_CAP_PROP_FRAME_COUNT = 7


class OpenCVVideoProbe(VideoMetadataProbe):
    """Probes video metadata via ``cv2.VideoCapture``."""

    def probe(self, path: str) -> VideoMetadata:
        capture = self._open(path)
        if capture is None:
            return VideoMetadata()
        try:
            if not capture.isOpened():
                return VideoMetadata()
            fps = max(0.0, float(capture.get(_CAP_PROP_FPS)))
            frame_count = max(0, int(capture.get(_CAP_PROP_FRAME_COUNT)))
            width = max(0, int(capture.get(_CAP_PROP_FRAME_WIDTH)))
            height = max(0, int(capture.get(_CAP_PROP_FRAME_HEIGHT)))
            duration = frame_count / fps if fps > 0 else 0.0
            return VideoMetadata(
                duration_seconds=duration,
                fps=fps,
                width=width,
                height=height,
                frame_count=frame_count,
            )
        finally:
            capture.release()

    @staticmethod
    def _open(path: str) -> Any | None:
        """Open a capture for ``path``; return ``None`` if OpenCV is unavailable."""
        try:
            import cv2  # noqa: PLC0415 - intentional lazy import of heavy dep
        except ImportError:
            logger.info("OpenCV not installed; skipping video metadata probe")
            return None
        try:
            return cv2.VideoCapture(path)
        except Exception:  # noqa: BLE001 - a probe failure must never block upload
            logger.warning("failed to open %s for metadata probe", path)
            return None


__all__ = ["OpenCVVideoProbe"]
