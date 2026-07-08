"""
tests/video_analysis/conftest.py
--------------------------------
Shared fixtures and helpers for the Video Analysis test suite.

Two tiers are supported, both wiring the **real** stack with no mocks of the
subject under test:

* *Service-level* fixtures give an in-memory :class:`UploadedVideoRepository`, a
  real filesystem :class:`~video_analysis.storage.FilesystemVideoStore` over a
  temp directory, the real :class:`~video_analysis.probe.OpenCVVideoProbe`, and a
  controllable fake :class:`~processing.ports.ProcessingEngine` /
  :class:`~video_analysis.ports.AnalysisGateway` so the
  :class:`~video_analysis.service.VideoAnalysisService` orchestration is tested
  deterministically without threads.
* *REST-level* fixtures build the real
  :class:`~video_analysis.api.container.VideoAnalysisContainer` (identity,
  processing engine on the placeholder pipeline, and the composed read-side
  platform on one in-memory event bus) and a :class:`TestClient` over the real
  app, exactly as production composes it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from composition import PlatformAnalysis, PlatformConfig, SubsystemToggles
from identity.config import IdentityConfig
from processing.domain import (
    ProcessingHealth,
    ProcessingJob,
    ProcessingSession,
    ProcessingState,
)
from storage import BridgeMode, StorageConfig
from cameras.domain import Camera
from runtime.config import RuntimeConfig

from video_analysis.api.config import VideoAnalysisApiSettings
from video_analysis.api.container import (
    VideoAnalysisContainer,
    build_video_analysis_container,
)
from video_analysis.api.factory import create_video_analysis_app
from video_analysis.config import VideoAnalysisConfig
from video_analysis.domain import UploadedVideo
from video_analysis.ports import UploadedVideoRepository
from tests.identity.conftest import FakeClock


# ── In-memory repository ────────────────────────────────────────────────────
class InMemoryUploadedVideoRepository(UploadedVideoRepository):
    """A dict-backed uploaded-video repository for service tests."""

    def __init__(self) -> None:
        self._videos: dict[UUID, UploadedVideo] = {}

    def add(self, video: UploadedVideo) -> None:
        self._videos[video.video_id] = video

    def get(self, video_id: UUID) -> UploadedVideo | None:
        return self._videos.get(video_id)

    def update(self, video: UploadedVideo) -> None:
        self._videos[video.video_id] = video

    def remove(self, video_id: UUID) -> None:
        self._videos.pop(video_id, None)

    def list_for_project(self, project_id: UUID) -> list[UploadedVideo]:
        return [
            v
            for v in self._videos.values()
            if v.project_id == project_id
        ]


# ── Controllable fake processing engine ─────────────────────────────────────
class FakeProcessingEngine:
    """
    A fake :class:`~processing.ports.ProcessingEngine` for deterministic tests.

    It records started/stopped jobs and returns a scripted
    :class:`~processing.domain.ProcessingSession` per job (defaulting to a live
    RUNNING session once started). Tests drive completion by assigning a new
    session via :meth:`set_session`.
    """

    def __init__(self) -> None:
        self.started: list[tuple[ProcessingJob, Camera]] = []
        self.stopped: list[UUID] = []
        self._sessions: dict[UUID, ProcessingSession] = {}

    def start(self, job: ProcessingJob, camera: Camera) -> None:
        self.started.append((job, camera))
        self._sessions[job.job_id] = ProcessingSession(
            job_id=job.job_id,
            session_id=uuid4(),
            state=ProcessingState.RUNNING,
            frames_processed=0,
            events_published=0,
        )

    def stop(self, job_id: UUID) -> None:
        self.stopped.append(job_id)
        self._sessions.pop(job_id, None)

    def restart(self, job: ProcessingJob, camera: Camera) -> None:
        self.stop(job.job_id)
        self.start(job, camera)

    def pause(self, job_id: UUID) -> None:  # pragma: no cover - unused
        return None

    def resume(self, job_id: UUID) -> None:  # pragma: no cover - unused
        return None

    def status(self, job_id: UUID) -> ProcessingSession | None:
        return self._sessions.get(job_id)

    def health(self, job_id: UUID) -> ProcessingHealth | None:  # pragma: no cover
        return None

    def close(self) -> None:  # pragma: no cover - unused
        self._sessions.clear()

    def set_session(self, job_id: UUID, session: ProcessingSession) -> None:
        """Script the session the engine will report for ``job_id``."""
        self._sessions[job_id] = session


# ── Fake analysis gateway ───────────────────────────────────────────────────
class FakeAnalysisGateway:
    """A fake :class:`~video_analysis.ports.AnalysisGateway` recording calls."""

    def __init__(self, analysis: PlatformAnalysis | None = None) -> None:
        self.flush_calls = 0
        self.windows: list[Any] = []
        self._analysis = analysis or PlatformAnalysis(
            snapshot=None, evaluation=None, report=None
        )

    def flush(self) -> None:
        self.flush_calls += 1

    def analyze(self, window: Any) -> PlatformAnalysis:
        self.windows.append(window)
        return self._analysis


# ── Service-level fixtures ──────────────────────────────────────────────────
@pytest.fixture
def clock() -> FakeClock:
    """A fake clock frozen at a fixed instant."""
    return FakeClock()


@pytest.fixture
def video_config() -> VideoAnalysisConfig:
    """A small-batch video config so runs are cheap and complete quickly."""
    return VideoAnalysisConfig(max_frames=5)


@pytest.fixture
def videos_repo() -> InMemoryUploadedVideoRepository:
    """An in-memory uploaded-video repository."""
    return InMemoryUploadedVideoRepository()


@pytest.fixture
def fake_engine() -> FakeProcessingEngine:
    """A controllable fake processing engine."""
    return FakeProcessingEngine()


@pytest.fixture
def fake_gateway() -> FakeAnalysisGateway:
    """A fake analysis gateway returning an empty analysis."""
    return FakeAnalysisGateway()


# ── REST-level fixtures ─────────────────────────────────────────────────────
def _test_runtime_config() -> RuntimeConfig:
    """A quiet, in-memory runtime config for REST tests."""
    return RuntimeConfig(
        platform=PlatformConfig(
            toggles=SubsystemToggles(realtime=False),
            storage=StorageConfig.sqlite(":memory:"),
            bridge_mode=BridgeMode.IMMEDIATE,
        ),
        identity=IdentityConfig.for_testing(),
        restore_cameras=False,
        restore_jobs=False,
        auto_recover=False,
        health_interval_seconds=3600.0,
        use_cv_pipeline=False,
    )


@pytest.fixture
def container(tmp_path: Path) -> Iterator[VideoAnalysisContainer]:
    """
    A real in-memory video-analysis container (schema created, placeholder CV).

    Pins the deterministic placeholder pipeline and a tiny frame budget so an
    offline run over the temporary VIDEO_FILE camera emits a finite, known number
    of events and completes without OpenCV or YOLO.
    """
    c = build_video_analysis_container(
        IdentityConfig.for_testing(),
        video_config=VideoAnalysisConfig(
            storage_dir=str(tmp_path / "videos"), max_frames=5
        ),
        runtime_config=_test_runtime_config(),
        use_cv=False,
    )
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def client(container: VideoAnalysisContainer) -> Iterator[TestClient]:
    """A TestClient over the video app backed by the in-memory container."""
    app = create_video_analysis_app(
        settings=VideoAnalysisApiSettings(enable_cors=False),
        container=container,
    )
    with TestClient(app) as test_client:
        yield test_client


# ── Helpers ──────────────────────────────────────────────────────────────
def wait_until(predicate: Callable[[], bool], *, timeout: float = 5.0) -> bool:
    """Poll ``predicate`` until true or ``timeout`` elapses; return the result."""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def auth_headers(access_token: str) -> dict[str, str]:
    """Build a bearer Authorization header."""
    return {"Authorization": f"Bearer {access_token}"}


def register_and_login(
    client: TestClient,
    *,
    email: str,
    password: str = "password123",
    full_name: str = "User",
) -> tuple[str, dict[str, str]]:
    """Register + login a user; return (user_id, bearer headers)."""
    registered = client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert registered.status_code == 201, registered.text
    user_id = str(registered.json()["id"])
    logged_in = client.post(
        "/auth/login", json={"email": email, "password": password}
    )
    assert logged_in.status_code == 200, logged_in.text
    return user_id, auth_headers(logged_in.json()["access_token"])


def create_org(client: TestClient, headers: dict[str, str], *, name: str) -> dict[str, Any]:
    """Create an organization and return its JSON body."""
    response = client.post("/organizations", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def create_project(
    client: TestClient, headers: dict[str, str], *, org_id: str, name: str
) -> dict[str, Any]:
    """Create a project and return its JSON body."""
    response = client.post(
        "/projects",
        json={"organization_id": org_id, "name": name},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def owner_with_project(
    client: TestClient, *, email: str = "owner@example.com"
) -> tuple[dict[str, str], str]:
    """Set up an owner with an org and a project; return (headers, project_id)."""
    _, headers = register_and_login(client, email=email)
    org = create_org(client, headers, name="Acme Retail")
    project = create_project(client, headers, org_id=org["id"], name="Store 1")
    return headers, project["id"]


def upload_sample(
    client: TestClient,
    headers: dict[str, str],
    *,
    project_id: str,
    filename: str = "clip.mp4",
    content: bytes = b"\x00\x11\x22\x33sample-video-bytes",
) -> dict[str, Any]:
    """Upload a small dummy file and return the created video JSON."""
    response = client.post(
        "/videos",
        data={"project_id": project_id},
        files={"file": (filename, content, "video/mp4")},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def make_session(
    job_id: UUID,
    *,
    state: ProcessingState,
    frames: int = 0,
    events: int = 0,
    error: str | None = None,
) -> ProcessingSession:
    """Build a :class:`ProcessingSession` for scripting the fake engine."""
    return ProcessingSession(
        job_id=job_id,
        session_id=uuid4(),
        state=state,
        frames_processed=frames,
        events_published=events,
        last_error=error,
    )


def make_uploaded_video(
    *,
    project_id: UUID | None = None,
    now: datetime | None = None,
    **overrides: Any,
) -> UploadedVideo:
    """Build an :class:`UploadedVideo` with sensible defaults for unit tests."""
    from datetime import timezone

    stamp = now or datetime(2026, 1, 1, tzinfo=timezone.utc)
    fields: dict[str, Any] = {
        "video_id": uuid4(),
        "project_id": project_id or uuid4(),
        "camera_id": uuid4(),
        "job_id": uuid4(),
        "original_filename": "clip.mp4",
        "stored_filename": "stored.mp4",
        "path": "/tmp/stored.mp4",
        "created_at": stamp,
        "updated_at": stamp,
    }
    fields.update(overrides)
    return UploadedVideo(**fields)
