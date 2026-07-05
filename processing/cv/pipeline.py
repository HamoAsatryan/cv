"""
processing/cv/pipeline.py
-------------------------
Composition of the real CV stages into the frozen
:class:`~processing.pipeline.StagedDetectionPipeline`, realising the milestone's
stage diagram with production adapters::

    FrameDecoder → YOLO Detector → ByteTrack Tracker → CV Event Builder

Nothing here redesigns the framework: it reuses the frozen
:class:`StagedDetectionPipeline` and simply supplies real stages in place of the
placeholders. :func:`cv_pipeline_factory` adapts this to the engine's
:data:`~processing.engine.PipelineFactory` seam so a real pipeline can be
injected wherever the placeholder one was used, and per-camera fps/frame-rate are
aligned automatically.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from cameras.domain import Camera

from processing.cv.config import CVPipelineConfig
from processing.cv.decoder import OpenCVFrameDecoder
from processing.cv.detectors import YoloDetector
from processing.cv.event_builder import CVEventBuilder
from processing.cv.frame_sources import build_cv_frame_source
from processing.cv.trackers import ByteTrackTracker
from processing.domain import ProcessingProfile
from processing.engine import FrameSourceFactory, PipelineFactory
from processing.pipeline import StagedDetectionPipeline
from processing.ports import Detector, FrameSource, Tracker

__all__ = [
    "build_cv_pipeline",
    "align_config_to_camera",
    "cv_pipeline_factory",
    "cv_frame_source_factory",
    "CVEngineFactories",
    "build_cv_engine_factories",
]


def build_cv_pipeline(
    *,
    source: str,
    config: CVPipelineConfig,
    detector: Detector | None = None,
    tracker: Tracker | None = None,
    model: Any | None = None,
) -> StagedDetectionPipeline:
    """
    Build the real detect→track→build pipeline for one camera source.

    Args:
        source: The camera/job ``event_source`` stamped on every built event.
        config: The :class:`CVPipelineConfig` tuning every stage.
        detector: An override :class:`~processing.ports.Detector` (defaults to a
            :class:`~processing.cv.detectors.YoloDetector` from ``config``).
        tracker: An override :class:`~processing.ports.Tracker` (defaults to a
            :class:`~processing.cv.trackers.ByteTrackTracker` from ``config``).
        model: A pre-built detection model handed to the default YOLO detector
            (ignored when ``detector`` is supplied).

    Returns:
        A :class:`StagedDetectionPipeline` wired with the real CV stages.
    """
    decoder = OpenCVFrameDecoder(config.decoder)
    real_detector = (
        detector if detector is not None else YoloDetector(config.detector, model=model)
    )
    real_tracker = (
        tracker if tracker is not None else ByteTrackTracker(config.tracker)
    )
    event_builder = CVEventBuilder(source=source, config=config.events)
    return StagedDetectionPipeline(
        decoder=decoder,
        detector=real_detector,
        tracker=real_tracker,
        event_builder=event_builder,
    )


def align_config_to_camera(
    config: CVPipelineConfig, camera: Camera
) -> CVPipelineConfig:
    """
    Return a copy of ``config`` whose frame rates match the camera's fps.

    Keeps the event builder's ``time_sec`` and ByteTrack's motion model
    consistent with the physical source without the caller repeating the camera
    fps in three places.
    """
    fps = camera.settings.fps
    return replace(
        config,
        events=replace(config.events, fps=fps),
        tracker=replace(config.tracker, frame_rate=fps),
    )


def cv_pipeline_factory(config: CVPipelineConfig) -> PipelineFactory:
    """
    Adapt :func:`build_cv_pipeline` to the engine's :data:`PipelineFactory` seam.

    The returned callable builds a real CV pipeline for a given camera/profile,
    aligning fps to the camera, and is a drop-in for
    ``build_processing_engine(pipeline_factory=...)``.

    Pair it with :func:`cv_frame_source_factory` (or use the bundled
    :func:`build_cv_engine_factories`) so the engine also pulls real pixels from
    an :class:`~processing.cv.frame_sources.OpenCVFrameSource`; on its own this
    factory is fed the engine's frame source, which is the placeholder source
    unless a matching ``source_factory`` is injected too.
    """

    def factory(camera: Camera, profile: ProcessingProfile) -> StagedDetectionPipeline:
        aligned = align_config_to_camera(config, camera)
        return build_cv_pipeline(source=camera.event_source, config=aligned)

    return factory


def cv_frame_source_factory(
    config: CVPipelineConfig | None = None,
) -> FrameSourceFactory:
    """
    Adapt :func:`build_cv_frame_source` to the engine's :data:`FrameSourceFactory`.

    The returned callable builds a real OpenCV-backed
    :class:`~processing.cv.frame_sources.OpenCVFrameSource` for a given
    camera/profile — an RTSP stream, a USB device, or a video file — so the
    frozen :class:`~processing.engine.LocalProcessingEngine` captures real
    frames. It is a drop-in for ``build_processing_engine(source_factory=...)``.

    Args:
        config: Accepted for symmetry with :func:`cv_pipeline_factory` (the
            source is derived from the camera and profile, so it is currently
            unused); kept so both factories share one call shape.
    """

    def factory(camera: Camera, profile: ProcessingProfile) -> FrameSource:
        return build_cv_frame_source(camera, profile)

    return factory


@dataclass(frozen=True, slots=True)
class CVEngineFactories:
    """
    The matching pair of engine seams for the full real CV runtime.

    Attributes:
        source_factory: Builds the real OpenCV frame source per camera/profile.
        pipeline_factory: Builds the real YOLO → ByteTrack → CV-event pipeline.
    """

    source_factory: FrameSourceFactory
    pipeline_factory: PipelineFactory


def build_cv_engine_factories(
    config: CVPipelineConfig | None = None,
) -> CVEngineFactories:
    """
    Build the source + pipeline factories that turn the engine into the real
    Computer Vision runtime.

    The two factories are the exact seams
    :class:`~processing.engine.LocalProcessingEngine` exposes, so wiring them
    makes the engine's execution path::

        Camera → OpenCV VideoCapture → Decoder → YOLO → ByteTrack
               → CV Event Builder → EventBus

    with no duplicated CV code and no change to the frozen engine, processor, or
    sink.

    Args:
        config: The :class:`CVPipelineConfig` tuning every stage (defaults to an
            all-defaults config).

    Returns:
        A :class:`CVEngineFactories` pair for
        ``build_processing_engine(source_factory=..., pipeline_factory=...)``.
    """
    resolved = config if config is not None else CVPipelineConfig()
    return CVEngineFactories(
        source_factory=cv_frame_source_factory(resolved),
        pipeline_factory=cv_pipeline_factory(resolved),
    )
