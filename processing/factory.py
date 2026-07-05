"""
processing/factory.py
---------------------
Composition helpers for the Processing context.

* :func:`build_processing_engine` builds the long-lived
  :class:`~processing.engine.LocalProcessingEngine` bound to an event bus and
  clock — the runtime a container owns for the whole application lifetime.
* :func:`build_processing_service` builds a per-request
  :class:`~processing.service.ProcessingService` bound to a session, wiring the
  SQL job repository and the (frozen) SQL camera repository over that session
  alongside the shared engine and clock.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from cameras.repository import SqlCameraRepository
from event_bus import EventBus
from identity.ports.clock import Clock

from processing.engine import (
    FrameSourceFactory,
    LocalProcessingEngine,
    PipelineFactory,
)
from processing.ports import ProcessingEngine, ProcessingStateStore
from processing.repository import SqlProcessingJobRepository
from processing.service import ProcessingService


def build_processing_engine(
    *,
    bus: EventBus,
    clock: Clock,
    state_store: ProcessingStateStore | None = None,
    pipeline_factory: PipelineFactory | None = None,
    source_factory: FrameSourceFactory | None = None,
) -> LocalProcessingEngine:
    """
    Build the shared :class:`LocalProcessingEngine`.

    Passing both a ``source_factory`` and a ``pipeline_factory`` (e.g. the CV
    factories from :func:`processing.cv.pipeline.build_cv_engine_factories`)
    turns the engine into the full production Computer Vision runtime; omitting
    them keeps the deterministic all-placeholder runtime.
    """
    return LocalProcessingEngine(
        bus=bus,
        clock=clock,
        state_store=state_store,
        pipeline_factory=pipeline_factory,
        source_factory=source_factory,
    )


def build_processing_service(
    session: Session, *, engine: ProcessingEngine, clock: Clock
) -> ProcessingService:
    """Build a :class:`ProcessingService` bound to ``session`` and the engine."""
    return ProcessingService(
        jobs=SqlProcessingJobRepository(session),
        cameras=SqlCameraRepository(session),
        engine=engine,
        clock=clock,
    )


__all__ = ["build_processing_engine", "build_processing_service"]
