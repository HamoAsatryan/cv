"""
processing.cv
=============
The **Computer Vision runtime**: real adapters that replace the placeholder
Processing Pipeline stages with production frame sources and inference.

This package implements *only adapters* for the frozen Processing Framework —
it introduces no new ports, no new event types, and does not redesign the
pipeline. Every class here implements an existing
:mod:`processing.ports` interface:

    Camera → OpenCVFrameSource → OpenCVFrameDecoder → YoloDetector
           → ByteTrackTracker → CVEventBuilder → EventBus

* **Frame sources** — :class:`OpenCVFrameSource` and its RTSP/USB/video-file
  profiles, backed by ``cv2.VideoCapture`` (FFmpeg backend where appropriate).
* **Decoder** — :class:`OpenCVFrameDecoder` (resize / colour / contiguity).
* **Detector** — :class:`YoloDetector` (YOLOv8 & YOLO11 via Ultralytics), plus a
  registry (:func:`register_detector` / :func:`build_detector`) for future
  detector back-ends.
* **Tracker** — :class:`ByteTrackTracker` (ByteTrack via ``supervision``).
* **Event builder** — :class:`CVEventBuilder`, emitting the existing
  :class:`~event_types.EntryEvent` / :class:`~event_types.ExitEvent` /
  :class:`~event_types.PurchaseEvent`.
* **Composition** — :func:`build_cv_pipeline`, :func:`cv_pipeline_factory`, and
  :func:`build_cv_camera_processor` (full real runtime on the frozen processor).

All heavy dependencies (OpenCV, Torch/Ultralytics, supervision) are imported
lazily, so importing this package and composing pipelines never requires them; a
missing one surfaces as a typed :class:`DependencyMissingError` at run time.
"""

from __future__ import annotations

from processing.cv.benchmark import (
    BenchmarkResult,
    SyntheticFrameSource,
    benchmark_pipeline,
)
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
from processing.cv.decoder import OpenCVFrameDecoder
from processing.cv.detectors import (
    DetectorFactory,
    YoloDetector,
    available_detectors,
    build_detector,
    register_detector,
)
from processing.cv.errors import (
    CVRuntimeError,
    DependencyMissingError,
    DetectorError,
    FrameSourceError,
)
from processing.cv.event_builder import CVEventBuilder
from processing.cv.frame_sources import (
    CaptureBackend,
    OpenCVFrameSource,
    RtspFrameSource,
    UsbFrameSource,
    VideoCapture,
    VideoFileFrameSource,
    build_cv_frame_source,
)
from processing.cv.geometry import (
    box_center,
    box_foot,
    point_in_polygon,
    side_of_line,
)
from processing.cv.availability import (
    REQUIRED_CV_PACKAGES,
    cv_runtime_available,
    missing_cv_dependencies,
)
from processing.cv.pipeline import (
    CVEngineFactories,
    align_config_to_camera,
    build_cv_engine_factories,
    build_cv_pipeline,
    cv_frame_source_factory,
    cv_pipeline_factory,
)
from processing.cv.runtime import build_cv_camera_processor
from processing.cv.trackers import ByteTrackTracker

__all__ = [
    # Errors
    "CVRuntimeError",
    "FrameSourceError",
    "DetectorError",
    "DependencyMissingError",
    # Config
    "Device",
    "YoloVariant",
    "DetectorConfig",
    "TrackerConfig",
    "DecoderConfig",
    "LineCrossingConfig",
    "CashierZoneConfig",
    "EventBuilderConfig",
    "CVPipelineConfig",
    # Frame sources
    "CaptureBackend",
    "VideoCapture",
    "OpenCVFrameSource",
    "RtspFrameSource",
    "UsbFrameSource",
    "VideoFileFrameSource",
    "build_cv_frame_source",
    # Decoder
    "OpenCVFrameDecoder",
    # Detector
    "YoloDetector",
    "DetectorFactory",
    "register_detector",
    "build_detector",
    "available_detectors",
    # Tracker
    "ByteTrackTracker",
    # Event builder
    "CVEventBuilder",
    # Geometry
    "box_center",
    "box_foot",
    "side_of_line",
    "point_in_polygon",
    # Composition
    "build_cv_pipeline",
    "align_config_to_camera",
    "cv_pipeline_factory",
    "cv_frame_source_factory",
    "CVEngineFactories",
    "build_cv_engine_factories",
    "build_cv_camera_processor",
    # Availability (dependency detection for graceful fallback)
    "REQUIRED_CV_PACKAGES",
    "cv_runtime_available",
    "missing_cv_dependencies",
    # Benchmark
    "BenchmarkResult",
    "SyntheticFrameSource",
    "benchmark_pipeline",
]
