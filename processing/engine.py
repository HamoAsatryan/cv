"""
processing/engine.py
--------------------
:class:`LocalProcessingEngine` — the in-process
:class:`~processing.ports.ProcessingEngine` that owns every live run.

The engine is the runtime's single source of truth for "what is executing right
now". It builds a :class:`~processing.processor.PipelineCameraProcessor` per job
(source → pipeline → sink), runs it on a daemon thread, and exposes live
:class:`~processing.domain.ProcessingSession` / :class:`ProcessingHealth`
snapshots. It publishes **only** through the injected
:class:`~event_bus.EventBus` and never persists domain state itself; when a run
reaches a terminal state on its own (a batch completes, or a fault occurs) it
notifies the optional :class:`~processing.ports.ProcessingStateStore` so the
persisted job record can catch up.

The detection pipeline is supplied by an injectable factory (defaulting to the
all-placeholder pipeline), which is the seam where a real detector back-end is
introduced without touching the engine.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from cameras.domain import Camera
from event_bus import EventBus
from identity.ports.clock import Clock

from processing.domain import (
    ProcessingHealth,
    ProcessingJob,
    ProcessingProfile,
    ProcessingSession,
    ProcessingState,
    classify_health,
)
from processing.pipeline import build_default_pipeline
from processing.ports import (
    DetectionPipeline,
    FrameSource,
    ProcessingEngine,
    ProcessingStateStore,
)
from processing.processor import PipelineCameraProcessor
from processing.sinks import EventBusFrameSink
from processing.sources import build_frame_source

__all__ = ["LocalProcessingEngine", "PipelineFactory", "FrameSourceFactory"]

logger = logging.getLogger(__name__)

#: Builds the per-job detection pipeline; the seam for real detector back-ends.
PipelineFactory = Callable[[Camera, ProcessingProfile], DetectionPipeline]

#: Builds the per-job frame source; the seam for real capture back-ends
#: (e.g. OpenCV ``cv2.VideoCapture``). Symmetric to :data:`PipelineFactory` so a
#: real source and a real pipeline are injected together without redesign.
FrameSourceFactory = Callable[[Camera, ProcessingProfile], FrameSource]

#: How long to wait for a processor thread to wind down on stop/close.
_JOIN_TIMEOUT_SECONDS = 5.0


def _default_pipeline_factory(
    camera: Camera, profile: ProcessingProfile
) -> DetectionPipeline:
    """Build the default all-placeholder pipeline for a camera/profile."""
    return build_default_pipeline(
        source=camera.event_source,
        fps=camera.settings.fps,
        detection_interval=profile.detection_interval,
    )


def _default_source_factory(
    camera: Camera, profile: ProcessingProfile
) -> FrameSource:
    """Build the default placeholder frame source for a camera/profile."""
    return build_frame_source(camera, profile)


@dataclass(slots=True)
class _Run:
    """A live run: its processor and the thread executing it."""

    processor: PipelineCameraProcessor
    thread: threading.Thread


class LocalProcessingEngine(ProcessingEngine):
    """
    Thread-per-job in-process processing engine.

    Args:
        bus: The event bus every job publishes through (the Event System).
        clock: The shared time source for run/frame timestamps.
        state_store: Optional write-back for terminal state changes the runtime
            observes on its own (completion/fault).
        pipeline_factory: Builds the detection pipeline for a job (defaults to
            the all-placeholder pipeline).
        source_factory: Builds the frame source for a job (defaults to the
            placeholder source). Injecting a real source (e.g. the OpenCV
            ``cv2.VideoCapture`` source) alongside a real ``pipeline_factory`` is
            what turns the engine into the full production CV runtime.
    """

    def __init__(
        self,
        *,
        bus: EventBus,
        clock: Clock,
        state_store: ProcessingStateStore | None = None,
        pipeline_factory: PipelineFactory | None = None,
        source_factory: FrameSourceFactory | None = None,
    ) -> None:
        self._bus = bus
        self._clock = clock
        self._state_store = state_store
        self._pipeline_factory = (
            pipeline_factory
            if pipeline_factory is not None
            else _default_pipeline_factory
        )
        self._source_factory = (
            source_factory
            if source_factory is not None
            else _default_source_factory
        )
        self._runs: dict[UUID, _Run] = {}
        self._lock = threading.Lock()

    # ── Lifecycle control ─────────────────────────────────────────────────
    def start(self, job: ProcessingJob, camera: Camera) -> None:
        with self._lock:
            existing = self._runs.pop(job.job_id, None)
            if existing is not None:
                self._halt(existing)
            run = self._build_run(job, camera)
            self._runs[job.job_id] = run
            run.thread.start()
        logger.info("started processing job %s (camera %s)", job.job_id, camera.camera_id)

    def stop(self, job_id: UUID) -> None:
        with self._lock:
            run = self._runs.pop(job_id, None)
        if run is not None:
            self._halt(run)
            logger.info("stopped processing job %s", job_id)

    def restart(self, job: ProcessingJob, camera: Camera) -> None:
        self.stop(job.job_id)
        self.start(job, camera)

    def pause(self, job_id: UUID) -> None:
        with self._lock:
            run = self._runs.get(job_id)
        if run is not None:
            run.processor.pause()

    def resume(self, job_id: UUID) -> None:
        with self._lock:
            run = self._runs.get(job_id)
        if run is not None:
            run.processor.resume()

    # ── Introspection ─────────────────────────────────────────────────────
    def status(self, job_id: UUID) -> ProcessingSession | None:
        with self._lock:
            run = self._runs.get(job_id)
        return run.processor.session() if run is not None else None

    def health(self, job_id: UUID) -> ProcessingHealth | None:
        session = self.status(job_id)
        if session is None:
            return None
        state, detail = classify_health(session.state, session.last_error)
        return ProcessingHealth(
            job_id=job_id,
            state=session.state,
            health=state,
            detail=detail,
            checked_at=self._clock.now(),
            frames_processed=session.frames_processed,
            events_published=session.events_published,
            last_error=session.last_error,
        )

    def is_live(self, job_id: UUID) -> bool:
        """Whether a run for ``job_id`` is currently registered."""
        with self._lock:
            return job_id in self._runs

    def close(self) -> None:
        with self._lock:
            runs = list(self._runs.values())
            self._runs.clear()
        for run in runs:
            self._halt(run)

    # ── Internals ─────────────────────────────────────────────────────────
    def _build_run(self, job: ProcessingJob, camera: Camera) -> _Run:
        source = self._source_factory(camera, job.profile)
        pipeline = self._pipeline_factory(camera, job.profile)
        sink = EventBusFrameSink(self._bus)
        processor = PipelineCameraProcessor(
            job_id=job.job_id,
            source=source,
            pipeline=pipeline,
            sink=sink,
            clock=self._clock,
            frame_interval_seconds=job.profile.frame_interval_seconds,
            on_terminal=self._on_terminal,
        )
        thread = threading.Thread(
            target=processor.run,
            name=f"processing-{job.job_id}",
            daemon=True,
        )
        return _Run(processor=processor, thread=thread)

    @staticmethod
    def _halt(run: _Run) -> None:
        run.processor.stop()
        if run.thread.is_alive():
            run.thread.join(timeout=_JOIN_TIMEOUT_SECONDS)

    def _on_terminal(
        self, job_id: UUID, state: ProcessingState, detail: str | None
    ) -> None:
        if self._state_store is not None:
            self._state_store.record_state(job_id, state, detail)
