"""Validation tests for the CV configuration value objects."""

from __future__ import annotations

import pytest

from processing.cv.config import (
    CashierZoneConfig,
    CVPipelineConfig,
    DecoderConfig,
    DetectorConfig,
    Device,
    EventBuilderConfig,
    LineCrossingConfig,
    TrackerConfig,
    YoloVariant,
)


def test_defaults_compose_into_pipeline_config() -> None:
    config = CVPipelineConfig()
    assert config.detector.model_path == "yolov8n.pt"
    assert config.detector.variant is YoloVariant.YOLOV8
    assert config.detector.device is Device.AUTO
    assert config.tracker.frame_rate == 25
    assert config.events.fps == 25


@pytest.mark.parametrize(
    "kwargs",
    [
        {"model_path": ""},
        {"confidence": 1.5},
        {"iou": -0.1},
        {"image_size": 0},
        {"max_detections": 0},
    ],
)
def test_detector_config_rejects_bad_values(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        DetectorConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"activation_threshold": 2.0},
        {"minimum_matching_threshold": -1.0},
        {"lost_track_buffer": -1},
        {"frame_rate": 0},
        {"minimum_consecutive_frames": 0},
    ],
)
def test_tracker_config_rejects_bad_values(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        TrackerConfig(**kwargs)  # type: ignore[arg-type]


def test_decoder_requires_both_resize_dimensions() -> None:
    with pytest.raises(ValueError):
        DecoderConfig(target_width=640)
    resizing = DecoderConfig(target_width=640, target_height=480)
    assert resizing.resizes is True
    assert DecoderConfig().resizes is False


def test_line_crossing_validation() -> None:
    with pytest.raises(ValueError):
        LineCrossingConfig(start=(0.0, 0.0), end=(0.0, 0.0))
    with pytest.raises(ValueError):
        LineCrossingConfig(start=(0.0, 0.0), end=(1.0, 1.0), entry_direction="sideways")
    ok = LineCrossingConfig(start=(0.0, 0.0), end=(1.0, 1.0), entry_direction="left")
    assert ok.entry_direction == "left"


def test_cashier_zone_validation() -> None:
    with pytest.raises(ValueError):
        CashierZoneConfig(polygon=((0.0, 0.0), (1.0, 1.0)))
    with pytest.raises(ValueError):
        CashierZoneConfig(polygon=((0.0, 0.0), (1.0, 0.0), (1.0, 1.0)), min_seconds=0.0)


def test_event_builder_validation() -> None:
    with pytest.raises(ValueError):
        EventBuilderConfig(fps=0)
    with pytest.raises(ValueError):
        EventBuilderConfig(track_timeout_frames=0)
