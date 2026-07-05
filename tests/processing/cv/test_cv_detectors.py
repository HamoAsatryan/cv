"""Tests for the YOLO detector adapter, result parsing, and registry."""

from __future__ import annotations

import importlib.util

import pytest

from processing.cv.config import DetectorConfig
from processing.cv.detectors import (
    YoloDetector,
    available_detectors,
    build_detector,
    register_detector,
)
from processing.cv.errors import DependencyMissingError, DetectorError
from processing.ports import Detector
from tests.processing.cv.conftest import FakeYoloModel, make_frame

_ULTRALYTICS_INSTALLED = importlib.util.find_spec("ultralytics") is not None


def test_process_parses_model_results_into_detections() -> None:
    model = FakeYoloModel(lambda _: [(10.0, 20.0, 40.0, 60.0, 0.8, 0)])
    detector = YoloDetector(DetectorConfig(), model=model)
    result = detector.process(make_frame(0))
    assert len(result.detections) == 1
    det = result.detections[0]
    assert det.label == "person"
    assert det.confidence == pytest.approx(0.8)
    assert det.box.x == 10.0 and det.box.width == 30.0 and det.box.height == 40.0


def test_process_returns_empty_for_none_frame_data() -> None:
    model = FakeYoloModel(lambda _: [(0.0, 0.0, 1.0, 1.0, 0.9, 0)])
    detector = YoloDetector(DetectorConfig(), model=model)
    result = detector.process(make_frame(0, data=None))
    assert result.detections == ()
    assert model.calls == 0  # no inference attempted on an empty frame


def test_process_handles_no_detections() -> None:
    detector = YoloDetector(DetectorConfig(), model=FakeYoloModel(lambda _: []))
    assert detector.process(make_frame(0)).detections == ()


def test_detector_name_reflects_variant() -> None:
    detector = YoloDetector(DetectorConfig(), model=FakeYoloModel(lambda _: []))
    assert "YoloDetector" in detector.name


def test_registry_lists_and_builds_known_detectors() -> None:
    names = available_detectors()
    assert {"yolo", "yolov8", "yolo11"}.issubset(set(names))
    built = build_detector("yolov8", DetectorConfig())
    assert isinstance(built, Detector)


def test_build_unknown_detector_raises() -> None:
    with pytest.raises(DetectorError):
        build_detector("does-not-exist", DetectorConfig())


def test_register_rejects_empty_name() -> None:
    with pytest.raises(ValueError):
        register_detector("", lambda config: YoloDetector(config))


@pytest.mark.skipif(
    _ULTRALYTICS_INSTALLED, reason="ultralytics is installed; missing-dep path not testable"
)
def test_missing_ultralytics_raises_typed_dependency_error() -> None:
    detector = YoloDetector(DetectorConfig())  # no injected model
    with pytest.raises(DependencyMissingError):
        detector.process(make_frame(0))
