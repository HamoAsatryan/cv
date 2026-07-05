"""
Runtime tests for the processor and the LocalProcessingEngine.

These exercise the real threading model: a finite (batch) source drives a run to
completion; a continuous (streaming) source is started, paused/resumed, and
stopped. Events are observed on a real in-process bus, proving the pipeline
publishes exclusively through the Event System.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from cameras.domain import Camera, CameraType
from local_event_bus import LocalEventBus

from processing.domain import (
    ProcessingJob,
    ProcessingProfile,
    ProcessingState,
)
from processing.engine import LocalProcessingEngine
from processing.pipeline import build_default_pipeline
from processing.ports import ProcessingStateStore
from processing.processor import PipelineCameraProcessor
from processing.sinks import EventBusFrameSink
from processing.sources import PlaceholderFrameSource
from tests.identity.conftest import FakeClock
from tests.processing.conftest import collect_events, wait_until

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


class _RecordingStateStore(ProcessingStateStore):
    """In-memory state store capturing terminal write-backs (no DB, no threads)."""

    def __init__(self) -> None:
        self.records: list[tuple[UUID, ProcessingState, str | None]] = []

    def record_state(
        self, job_id: UUID, state: ProcessingState, detail: str | None = None
    ) -> None:
        self.records.append((job_id, state, detail))


def _camera() -> Camera:
    return Camera(
        camera_id=uuid4(),
        project_id=uuid4(),
        name="Cam",
        stream_url="rtsp://camera.local/stream",
        type=CameraType.RTSP,
        created_at=NOW,
        updated_at=NOW,
    )


def _job(camera: Camera, profile: ProcessingProfile) -> ProcessingJob:
    return ProcessingJob(
        job_id=uuid4(),
        camera_id=camera.camera_id,
        project_id=camera.project_id,
        name="job",
        profile=profile,
        created_at=NOW,
        updated_at=NOW,
    )


# ── Processor (synchronous, deterministic) ──────────────────────────────────
def test_processor_runs_finite_source_to_completion() -> None:
    bus = LocalEventBus()
    events = collect_events(bus)
    source = PlaceholderFrameSource(descriptor="test", max_frames=5)
    sink = EventBusFrameSink(bus)
    processor = PipelineCameraProcessor(
        job_id=uuid4(),
        source=source,
        pipeline=build_default_pipeline(source="camera:test", fps=25),
        sink=sink,
        clock=FakeClock(),
    )
    processor.run()  # blocks until the finite source is exhausted

    session = processor.session()
    assert session.state is ProcessingState.COMPLETED
    assert session.frames_processed == 5
    assert session.events_published == 5
    assert len(events) == 5
    assert all(e.source == "camera:test" for e in events)


def test_processor_stop_requests_halt() -> None:
    bus = LocalEventBus()
    source = PlaceholderFrameSource(descriptor="test", max_frames=None)
    processor = PipelineCameraProcessor(
        job_id=uuid4(),
        source=source,
        pipeline=build_default_pipeline(source="camera:test"),
        sink=EventBusFrameSink(bus),
        clock=FakeClock(),
    )
    # Pre-stop so the loop exits on its first check without spinning forever.
    processor.stop()
    processor.run()
    assert processor.session().state is ProcessingState.STOPPED


# ── Engine (threaded) ───────────────────────────────────────────────────────
def test_engine_start_reports_running_then_stops() -> None:
    bus = LocalEventBus()
    engine = LocalProcessingEngine(bus=bus, clock=FakeClock())
    camera = _camera()
    job = _job(camera, ProcessingProfile.realtime())
    try:
        engine.start(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.RUNNING
        )
        health = engine.health(job.job_id)
        assert health is not None and health.is_healthy
    finally:
        engine.stop(job.job_id)
    assert engine.is_live(job.job_id) is False
    assert engine.status(job.job_id) is None
    engine.close()


def test_engine_pause_and_resume() -> None:
    bus = LocalEventBus()
    engine = LocalProcessingEngine(bus=bus, clock=FakeClock())
    camera = _camera()
    job = _job(camera, ProcessingProfile.realtime())
    try:
        engine.start(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.RUNNING
        )
        engine.pause(job.job_id)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.PAUSED
        )
        engine.resume(job.job_id)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.RUNNING
        )
    finally:
        engine.close()


def test_engine_batch_completes_and_writes_back_state() -> None:
    bus = LocalEventBus()
    events = collect_events(bus)
    store = _RecordingStateStore()
    engine = LocalProcessingEngine(bus=bus, clock=FakeClock(), state_store=store)
    camera = _camera()
    job = _job(camera, ProcessingProfile.offline_batch())
    try:
        engine.start(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.COMPLETED
        )
        assert len(events) > 0
        assert (job.job_id, ProcessingState.COMPLETED, None) in store.records
    finally:
        engine.close()


def test_engine_restart_replaces_run() -> None:
    bus = LocalEventBus()
    engine = LocalProcessingEngine(bus=bus, clock=FakeClock())
    camera = _camera()
    job = _job(camera, ProcessingProfile.realtime())
    try:
        engine.start(job, camera)
        assert wait_until(lambda: engine.status(job.job_id) is not None)
        first = engine.status(job.job_id)
        engine.restart(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.RUNNING
        )
        second = engine.status(job.job_id)
        assert first is not None and second is not None
        assert first.session_id != second.session_id
    finally:
        engine.close()
