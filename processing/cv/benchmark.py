"""
processing/cv/benchmark.py
--------------------------
A tiny, dependency-light performance harness for the CV pipeline.

It measures end-to-end throughput (frames/second) and event yield of any
:class:`~processing.ports.DetectionPipeline` over any
:class:`~processing.ports.FrameSource`, so the same harness benchmarks the real
YOLO/ByteTrack pipeline on a machine with the heavy stack installed *and* the
framework overhead with lightweight fakes on a machine without it.

:class:`SyntheticFrameSource` yields blank NumPy frames at a fixed resolution so
the decode→detect→track→build path can be exercised (and timed) without a real
camera or video file.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import numpy as np

from processing.ports import DetectionPipeline, Frame, FrameSource

__all__ = ["BenchmarkResult", "SyntheticFrameSource", "benchmark_pipeline"]


@dataclass(frozen=True, slots=True)
class BenchmarkResult:
    """
    An immutable result of one benchmark run.

    Attributes:
        frames: Frames pulled and processed.
        events: Events produced across all frames.
        elapsed_seconds: Wall-clock time spent processing (excludes warmup).
    """

    frames: int
    events: int
    elapsed_seconds: float

    @property
    def fps(self) -> float:
        """Throughput in frames per second (``0`` when nothing was timed)."""
        if self.elapsed_seconds <= 0.0:
            return 0.0
        return self.frames / self.elapsed_seconds

    @property
    def ms_per_frame(self) -> float:
        """Mean per-frame latency in milliseconds (``0`` when no frames)."""
        if self.frames <= 0:
            return 0.0
        return self.elapsed_seconds * 1000.0 / self.frames

    def to_dict(self) -> dict[str, float | int]:
        """Project onto a JSON-serialisable mapping."""
        return {
            "frames": self.frames,
            "events": self.events,
            "elapsed_seconds": round(self.elapsed_seconds, 6),
            "fps": round(self.fps, 3),
            "ms_per_frame": round(self.ms_per_frame, 4),
        }


class SyntheticFrameSource(FrameSource):
    """
    A finite frame source yielding blank NumPy frames (for benchmarks/tests).

    Args:
        frames: Number of frames to emit before end-of-stream.
        width: Frame width in pixels.
        height: Frame height in pixels.
        channels: Number of colour channels (``3`` == BGR).
    """

    def __init__(
        self,
        *,
        frames: int,
        width: int = 640,
        height: int = 480,
        channels: int = 3,
    ) -> None:
        if frames < 0:
            raise ValueError("frames must not be negative")
        self._frames = frames
        self._width = width
        self._height = height
        self._channels = channels
        self._index = 0
        self._open = False

    def open(self) -> None:
        self._open = True

    def read(self) -> Frame | None:
        if not self._open:
            raise RuntimeError("frame source must be opened before reading")
        if self._index >= self._frames:
            return None
        data: Any = np.zeros(
            (self._height, self._width, self._channels), dtype=np.uint8
        )
        frame = Frame(
            index=self._index,
            timestamp=datetime.now(timezone.utc),
            width=self._width,
            height=self._height,
            data=data,
        )
        self._index += 1
        return frame

    def close(self) -> None:
        self._open = False

    @property
    def descriptor(self) -> str:
        return f"synthetic:{self._width}x{self._height}:{self._frames}"


def benchmark_pipeline(
    *,
    source: FrameSource,
    pipeline: DetectionPipeline,
    warmup_frames: int = 0,
    max_frames: int | None = None,
    timer: Callable[[], float] = time.perf_counter,
) -> BenchmarkResult:
    """
    Run ``pipeline`` over ``source`` and measure throughput.

    Args:
        source: The frame source to pull from (opened/closed by this function).
        pipeline: The detection pipeline each frame is threaded through.
        warmup_frames: Frames processed before timing starts (excluded from the
            result), to discount one-off model/JIT warmup costs.
        max_frames: Stop after this many timed frames, or ``None`` to run until
            the source is exhausted.
        timer: Monotonic clock used for timing (injectable for tests).

    Returns:
        A :class:`BenchmarkResult` for the timed portion of the run.
    """
    source.open()
    try:
        for _ in range(warmup_frames):
            frame = source.read()
            if frame is None:
                return BenchmarkResult(frames=0, events=0, elapsed_seconds=0.0)
            pipeline.process(frame)

        frames = 0
        events = 0
        start = timer()
        while max_frames is None or frames < max_frames:
            frame = source.read()
            if frame is None:
                break
            events += len(pipeline.process(frame))
            frames += 1
        elapsed = timer() - start
    finally:
        source.close()

    return BenchmarkResult(frames=frames, events=events, elapsed_seconds=elapsed)
