"""
processing/cv/decoder.py
------------------------
:class:`OpenCVFrameDecoder` — a real :class:`~processing.ports.FrameDecoder`.

OpenCV frame sources already hand over *decoded* pixel arrays, so this stage's
job is normalisation, not demuxing: ensure the pixel buffer is C-contiguous
(inference back-ends require it), optionally convert BGR→RGB, and optionally
resize to a fixed inference resolution (updating the frame's declared size).

Colour conversion and contiguity use NumPy only; resizing lazily uses OpenCV.
A frame whose ``data`` is ``None`` (e.g. a placeholder frame) passes through
untouched, so the decoder is safe to compose in any pipeline.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from processing.cv.config import DecoderConfig
from processing.cv.errors import DependencyMissingError
from processing.ports import Frame, FrameDecoder

__all__ = ["OpenCVFrameDecoder"]


class OpenCVFrameDecoder(FrameDecoder):
    """
    Normalise a source frame into a pipeline/inference-ready frame.

    Args:
        config: The :class:`DecoderConfig` selecting resize/colour/contiguity.
    """

    def __init__(self, config: DecoderConfig | None = None) -> None:
        self._config = config if config is not None else DecoderConfig()

    def process(self, item: Frame) -> Frame:
        data = item.data
        if data is None:
            return item

        width = item.width
        height = item.height

        array: Any = np.asarray(data)
        if self._config.resizes:
            array = self._resize(array)
            width = self._config.target_width or width
            height = self._config.target_height or height
        if self._config.to_rgb and array.ndim == 3 and array.shape[2] == 3:
            array = array[:, :, ::-1]
        if self._config.ensure_contiguous:
            array = np.ascontiguousarray(array)

        return Frame(
            index=item.index,
            timestamp=item.timestamp,
            width=width,
            height=height,
            data=array,
        )

    def _resize(self, array: Any) -> Any:
        """Resize ``array`` to the configured target using OpenCV."""
        cv2 = _import_cv2()
        target = (self._config.target_width, self._config.target_height)
        return cv2.resize(array, target)


def _import_cv2() -> Any:
    """Import OpenCV lazily, raising a typed error when it is absent."""
    try:
        import cv2  # noqa: PLC0415 - intentional lazy import of heavy dep
    except ImportError as exc:  # pragma: no cover - exercised only without cv2
        raise DependencyMissingError(
            "opencv-python", purpose="frame resizing"
        ) from exc
    return cv2
