"""
processing/cv/runtime.py
------------------------
The full real Computer Vision runtime for one camera, realising the milestone's
end-to-end pipeline::

    Camera → OpenCV FrameSource → Decoder → YOLO → ByteTrack → EventBuilder → EventBus

:func:`build_cv_camera_processor` composes the real adapters into the **frozen**
:class:`~processing.processor.PipelineCameraProcessor` and the frozen
:class:`~processing.sinks.EventBusFrameSink`. Nothing in the framework is
modified or redesigned — the processor already accepts an injected source,
pipeline, and sink, so this is a pure composition-root wiring of real stages.

The returned processor exposes the same ``run``/``pause``/``resume``/``stop`` and
``session()`` surface the engine relies on, so it can be run directly (blocking,
for a finite/batch source) or on a background thread, and its live
:class:`~processing.domain.ProcessingSession` is observable throughout.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from cameras.domain import Camera
from event_bus import EventBus
from identity.ports.clock import Clock

from processing.cv.config import CVPipelineConfig
from processing.cv.frame_sources import (
    CaptureFactory,
    VideoCapture,
    build_cv_frame_source,
)
from processing.cv.pipeline import align_config_to_camera, build_cv_pipeline
from processing.domain import ProcessingProfile
from processing.processor import PipelineCameraProcessor, TerminalCallback
from processing.sinks import EventBusFrameSink

__all__ = ["build_cv_camera_processor"]


def build_cv_camera_processor(
    *,
    job_id: UUID,
    camera: Camera,
    profile: ProcessingProfile,
    bus: EventBus,
    clock: Clock,
    config: CVPipelineConfig,
    model: Any | None = None,
    capture: VideoCapture | None = None,
    capture_factory: CaptureFactory | None = None,
    on_terminal: TerminalCallback | None = None,
) -> PipelineCameraProcessor:
    """
    Wire a full real CV pipeline for ``camera`` into a frozen camera processor.

    Args:
        job_id: The processing job this run belongs to (stamped on snapshots).
        camera: The camera to capture from (its type/URL/resolution/fps drive
            the source and are aligned into the pipeline config).
        profile: The :class:`ProcessingProfile` (pacing + finiteness).
        bus: The event bus the terminal sink publishes onto (the Event System).
        clock: The shared time source for run/frame timestamps.
        config: The :class:`CVPipelineConfig` tuning every CV stage.
        model: Optional pre-built detection model (handed to the YOLO detector);
            enables running without triggering a lazy weights download.
        capture: Optional pre-opened capture (bypasses OpenCV; for tests).
        capture_factory: Optional capture constructor override.
        on_terminal: Optional callback fired once when the run ends (used to
            write the terminal state back to a persisted job record).

    Returns:
        A ready-to-run :class:`PipelineCameraProcessor` with real CV stages.
    """
    aligned = align_config_to_camera(config, camera)
    source = build_cv_frame_source(
        camera,
        profile,
        now=clock.now,
        capture=capture,
        capture_factory=capture_factory,
    )
    pipeline = build_cv_pipeline(
        source=camera.event_source, config=aligned, model=model
    )
    sink = EventBusFrameSink(bus)
    return PipelineCameraProcessor(
        job_id=job_id,
        source=source,
        pipeline=pipeline,
        sink=sink,
        clock=clock,
        frame_interval_seconds=profile.frame_interval_seconds,
        on_terminal=on_terminal,
    )
