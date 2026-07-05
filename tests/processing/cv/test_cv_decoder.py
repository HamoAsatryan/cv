"""Tests for the real OpenCV frame decoder (NumPy + lazy cv2 resize)."""

from __future__ import annotations

import numpy as np

from processing.cv.config import DecoderConfig
from processing.cv.decoder import OpenCVFrameDecoder
from tests.processing.cv.conftest import make_frame


def test_none_data_passes_through_untouched() -> None:
    decoder = OpenCVFrameDecoder()
    frame = make_frame(0, data=None)
    assert decoder.process(frame) is frame


def test_to_rgb_reverses_channel_order() -> None:
    data = np.zeros((2, 2, 3), dtype=np.uint8)
    data[..., 0] = 10  # B
    data[..., 2] = 30  # R
    decoder = OpenCVFrameDecoder(DecoderConfig(to_rgb=True))
    out = decoder.process(make_frame(0, data=data))
    assert out.data[0, 0, 0] == 30  # R now first
    assert out.data[0, 0, 2] == 10  # B now last


def test_ensure_contiguous_produces_contiguous_array() -> None:
    base = np.zeros((4, 4, 3), dtype=np.uint8)
    view = base[::2]  # non-contiguous view
    decoder = OpenCVFrameDecoder(DecoderConfig(ensure_contiguous=True))
    out = decoder.process(make_frame(0, width=4, height=2, data=view))
    assert out.data.flags["C_CONTIGUOUS"] is True


def test_resize_updates_dimensions() -> None:
    data = np.zeros((480, 640, 3), dtype=np.uint8)
    decoder = OpenCVFrameDecoder(DecoderConfig(target_width=320, target_height=240))
    out = decoder.process(make_frame(0, width=640, height=480, data=data))
    assert out.width == 320 and out.height == 240
    assert out.data.shape[:2] == (240, 320)
