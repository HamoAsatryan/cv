"""
processing
==========
The Processing Pipeline Platform: the pluggable bridge between managed
:class:`~cameras.domain.Camera` sources and the frozen Event System.

A :class:`ProcessingJob` describes the desired processing of exactly one camera.
The runtime :class:`ProcessingEngine` executes a job as an interchangeable
pipeline of stages::

    FrameSource → FrameDecoder → Detector → Tracker → EventBuilder → EventBus

Every stage is replaceable, and the pipeline publishes **only** through the
existing :class:`~event_bus.EventBus` — never bypassing the Event System.

This package ships the *framework* plus deterministic placeholder detector and
tracker adapters; real inference back-ends (YOLO, TensorRT, OpenVINO, ONNX
Runtime) drop in later by implementing :class:`~processing.ports.Detector`
without redesign. It depends only on Camera Management, the Event System, and
(at the composition edges) the shared identity infrastructure — never on
Analytics, Storage, Dashboard, Business, or Recommendation.
"""

from __future__ import annotations

from processing.domain import (
    HealthState,
    ProcessingHealth,
    ProcessingJob,
    ProcessingProfile,
    ProcessingSession,
    ProcessingState,
    ProfileName,
    classify_health,
)
from processing.engine import LocalProcessingEngine, PipelineFactory
from processing.errors import (
    ProcessingError,
    ProcessingJobAlreadyExistsError,
    ProcessingJobNotFoundError,
    ProcessingStateError,
)
from processing.factory import build_processing_engine, build_processing_service
from processing.permissions import (
    ALL_PROCESSING_PERMISSIONS,
    PROCESSING_CREATE,
    PROCESSING_READ,
    PROCESSING_RESTART,
    PROCESSING_START,
    PROCESSING_STOP,
    default_processing_registry,
    register_processing_permissions,
)
from processing.pipeline import (
    StagedDetectionPipeline,
    build_default_pipeline,
)
from processing.ports import (
    CameraProcessor,
    DetectionPipeline,
    Detector,
    EventBuilder,
    Frame,
    FrameSink,
    FrameSource,
    PipelineStage,
    ProcessingEngine,
    ProcessingJobRepository,
    ProcessingStateStore,
    Tracker,
)
from processing.service import ProcessingService, ProcessingStatus

__all__ = [
    # Domain
    "ProcessingState",
    "ProfileName",
    "HealthState",
    "ProcessingProfile",
    "ProcessingJob",
    "ProcessingSession",
    "ProcessingHealth",
    "classify_health",
    # Errors
    "ProcessingError",
    "ProcessingJobNotFoundError",
    "ProcessingJobAlreadyExistsError",
    "ProcessingStateError",
    # Ports
    "FrameSource",
    "FrameSink",
    "Frame",
    "PipelineStage",
    "Detector",
    "Tracker",
    "EventBuilder",
    "DetectionPipeline",
    "CameraProcessor",
    "ProcessingEngine",
    "ProcessingJobRepository",
    "ProcessingStateStore",
    # Runtime / pipeline
    "LocalProcessingEngine",
    "PipelineFactory",
    "StagedDetectionPipeline",
    "build_default_pipeline",
    # Service
    "ProcessingService",
    "ProcessingStatus",
    # Composition
    "build_processing_engine",
    "build_processing_service",
    # Permissions
    "PROCESSING_CREATE",
    "PROCESSING_READ",
    "PROCESSING_START",
    "PROCESSING_STOP",
    "PROCESSING_RESTART",
    "ALL_PROCESSING_PERMISSIONS",
    "register_processing_permissions",
    "default_processing_registry",
]
