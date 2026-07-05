"""
tests/processing/test_engine_seams.py
-------------------------------------
Tests for the engine's frame-source seam and the container's automatic
selection between the real Computer Vision pipeline and the placeholder.

These prove the *integration wiring* without any heavy CV dependency:

* :class:`~processing.engine.LocalProcessingEngine` now builds its frame source
  through an injectable ``source_factory`` (symmetric to ``pipeline_factory``),
  so a real source and pipeline are injected together.
* :func:`processing.api.container._resolve_engine_factories` chooses the CV
  factories when the stack is available and gracefully falls back otherwise —
  the decision the ``RuntimeManager`` and ``ProcessingEngine`` make automatically.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from cameras.domain import Camera, CameraType
from local_event_bus import LocalEventBus

from processing.api.container import _resolve_engine_factories
from processing.domain import ProcessingJob, ProcessingProfile, ProcessingState
from processing.engine import LocalProcessingEngine
from processing.ports import FrameSource
from processing.sources import PlaceholderFrameSource
from tests.identity.conftest import FakeClock
from tests.processing.conftest import wait_until

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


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


# ── The frame-source seam ────────────────────────────────────────────────────
def test_engine_uses_injected_source_factory() -> None:
    """The engine builds its source via the injected ``source_factory``."""
    bus = LocalEventBus()
    calls: list[tuple[Camera, ProcessingProfile]] = []

    def source_factory(camera: Camera, profile: ProcessingProfile) -> FrameSource:
        calls.append((camera, profile))
        return PlaceholderFrameSource(descriptor="injected", max_frames=4)

    engine = LocalProcessingEngine(
        bus=bus, clock=FakeClock(), source_factory=source_factory
    )
    camera = _camera()
    job = _job(camera, ProcessingProfile.offline_batch())
    try:
        engine.start(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.COMPLETED
        )
    finally:
        engine.close()

    # The injected factory was called exactly once, for this camera/job.
    assert len(calls) == 1
    assert calls[0][0] is camera
    assert calls[0][1] is job.profile


def test_engine_defaults_to_placeholder_source() -> None:
    """With no ``source_factory`` the engine keeps the placeholder source."""
    bus = LocalEventBus()
    engine = LocalProcessingEngine(bus=bus, clock=FakeClock())
    camera = _camera()
    job = _job(camera, ProcessingProfile.offline_batch())
    try:
        engine.start(job, camera)
        assert wait_until(
            lambda: (s := engine.status(job.job_id)) is not None
            and s.state is ProcessingState.COMPLETED
        )
        session = engine.status(job.job_id)
        assert session is not None
        assert session.frames_processed > 0
    finally:
        engine.close()


# ── Automatic CV/placeholder selection ───────────────────────────────────────
def test_resolve_factories_forced_placeholder() -> None:
    """``use_cv=False`` always selects the placeholder (None, None)."""
    source_factory, pipeline_factory = _resolve_engine_factories(
        use_cv=False, cv_config=None
    )
    assert source_factory is None
    assert pipeline_factory is None


def test_resolve_factories_falls_back_when_unavailable(monkeypatch) -> None:
    """When the CV stack is missing, resolution degrades to the placeholder."""
    import processing.cv.availability as availability

    monkeypatch.setattr(availability, "cv_runtime_available", lambda: False)
    monkeypatch.setattr(
        availability, "missing_cv_dependencies", lambda: ("cv2", "ultralytics")
    )

    # Auto-detect and forced-CV both fall back gracefully (no exception).
    assert _resolve_engine_factories(use_cv=None, cv_config=None) == (None, None)
    assert _resolve_engine_factories(use_cv=True, cv_config=None) == (None, None)


def test_resolve_factories_wires_cv_when_available() -> None:
    """With the real stack installed, auto-detect wires the CV factories."""
    from processing.cv.availability import cv_runtime_available

    if not cv_runtime_available():
        import pytest

        pytest.skip("CV stack not installed in this environment")

    source_factory, pipeline_factory = _resolve_engine_factories(
        use_cv=None, cv_config=None
    )
    assert callable(source_factory)
    assert callable(pipeline_factory)
