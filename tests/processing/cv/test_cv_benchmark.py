"""Tests for the CV performance benchmark harness."""

from __future__ import annotations

from collections.abc import Callable

from processing.cv.benchmark import (
    BenchmarkResult,
    SyntheticFrameSource,
    benchmark_pipeline,
)
from processing.cv.config import CVPipelineConfig, EventBuilderConfig, LineCrossingConfig
from processing.cv.pipeline import build_cv_pipeline
from processing.ports import BoundingBox, Detection
from tests.processing.cv.conftest import ListDetector, PassthroughTracker

LINE = LineCrossingConfig(
    start=(100.0, 0.0), end=(100.0, 200.0), entry_direction="left", cooldown_seconds=0.0
)


def _fixed_timer(values: list[float]) -> Callable[[], float]:
    iterator = iter(values)
    return lambda: next(iterator)


def _detection(center_x: float) -> Detection:
    return Detection(
        label="person",
        confidence=0.9,
        box=BoundingBox(x=center_x - 5.0, y=0.0, width=10.0, height=20.0),
    )


def test_benchmark_counts_frames_and_computes_fps() -> None:
    source = SyntheticFrameSource(frames=5, width=64, height=48)
    pipeline = build_cv_pipeline(
        source="camera:x",
        config=CVPipelineConfig(),
        detector=ListDetector(lambda _: []),
        tracker=PassthroughTracker(),
    )
    result = benchmark_pipeline(
        source=source, pipeline=pipeline, timer=_fixed_timer([1000.0, 1000.5])
    )
    assert isinstance(result, BenchmarkResult)
    assert result.frames == 5
    assert result.events == 0
    assert result.elapsed_seconds == 0.5
    assert result.fps == 10.0
    assert result.ms_per_frame == 100.0


def test_benchmark_counts_events_and_respects_max_frames() -> None:
    source = SyntheticFrameSource(frames=10)
    # Alternate left/right so every other frame produces a crossing event.
    positions = {i: (50.0 if i % 2 == 0 else 150.0) for i in range(10)}
    pipeline = build_cv_pipeline(
        source="camera:x",
        config=CVPipelineConfig(events=EventBuilderConfig(fps=25, line=LINE)),
        detector=ListDetector(lambda i: [_detection(positions[i])]),
        tracker=PassthroughTracker(),
    )
    result = benchmark_pipeline(
        source=source,
        pipeline=pipeline,
        max_frames=4,
        timer=_fixed_timer([0.0, 1.0]),
    )
    assert result.frames == 4
    # With no cooldown, the single track crosses on frames 1, 2 and 3 (frame 0
    # only records the initial side).
    assert result.events == 3


def test_benchmark_result_to_dict() -> None:
    result = BenchmarkResult(frames=10, events=3, elapsed_seconds=2.0)
    payload = result.to_dict()
    assert payload["frames"] == 10
    assert payload["fps"] == 5.0
