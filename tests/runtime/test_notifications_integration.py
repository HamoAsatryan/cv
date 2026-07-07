"""
tests/runtime/test_notifications_integration.py
------------------------------------------------
Integration tests for the Notification Platform's **runtime integration**.

They prove the Phase-3 wiring: a real :class:`~runtime.platform_runtime.\
PlatformRuntime` composes and lifecycle-manages a real
:class:`~notifications.engine.NotificationEngine` on the one shared event bus, so
every higher-level platform event the running system emits — startup / shutdown,
a rule evaluation, a recommendation, a runtime / camera / processing health
change, a finished video analysis — becomes a persisted notification purely off
the bus, with no polling.

No mocks of the subjects under test: the runtime, the engine, the routing policy,
the SQLite journal and the console provider are all real. Delivery is made
deterministic with an :class:`~notifications.dispatcher.InlineDispatchRunner`
(injected through the runtime's public seam), and the analytics stack runs
in-memory with immediate persistence, so each test drives the platform and then
reads the notifications the engine recorded.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from event_types import EntryEvent
from identity.config import IdentityConfig
from notifications.dispatcher import InlineDispatchRunner
from notifications.domain import Notification, NotificationCategory
from notifications.engine import SUBSCRIBED_EVENT_TYPES
from notifications.repository import SqlNotificationRepository
from platform_events import PlatformEventType, VideoAnalysisCompleted
from processing.api.container import ProcessingContainer, build_processing_container
from runtime.models import ComponentHealth, ComponentStatus
from runtime.platform_runtime import PlatformRuntime

from tests.runtime.conftest import runtime_config


# ── Fixtures ────────────────────────────────────────────────────────────────
@pytest.fixture
def container() -> Iterator[ProcessingContainer]:
    """An externally-owned, in-memory processing container (schema created)."""
    c = build_processing_container(IdentityConfig.for_testing(), use_cv=False)
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def runtime(container: ProcessingContainer) -> Iterator[PlatformRuntime]:
    """
    A started runtime with the notification engine wired and delivering inline.

    The inline dispatch runner makes every notification recorded and delivered
    synchronously on the publishing thread, so the tests never poll.
    """
    rt = PlatformRuntime(
        runtime_config(),
        processing_container=container,
        notification_runner=InlineDispatchRunner(),
    ).start()
    try:
        yield rt
    finally:
        rt.close()


# ── Helpers ─────────────────────────────────────────────────────────────────
def _notifications(
    container: ProcessingContainer,
    *,
    category: NotificationCategory | None = None,
) -> list[Notification]:
    """Read the notifications the engine persisted to the shared database."""
    database = container.identity.components.database
    with database.unit_of_work() as uow:
        return SqlNotificationRepository(uow.session).list(
            category=category, limit=500
        )


def _entry(track_id: int) -> EntryEvent:
    """A visitor-entry CV event (as a real camera pipeline would emit)."""
    return EntryEvent(
        source="entrance_camera",
        payload={
            "track_id": track_id,
            "frame": track_id,
            "time_sec": float(track_id),
            "zone": "cashier",
        },
    )


def _feed_and_analyze(runtime: PlatformRuntime) -> None:
    """Simulate a congested store, then run one read-side analysis pass."""
    for i in range(1, 11):
        runtime.event_bus.publish(_entry(i))
    runtime.platform.storage.bridge.flush()
    runtime.platform.analyze()


# ── Startup / shutdown ──────────────────────────────────────────────────────
def test_platform_started_notification(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """Starting the runtime publishes ``PlatformStarted`` → a notification."""
    started = _notifications(container, category=NotificationCategory.PLATFORM_STARTED)
    assert len(started) == 1
    assert started[0].source_event_type == PlatformEventType.PLATFORM_STARTED


def test_platform_stopped_notification(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """Stopping the runtime publishes ``PlatformStopped`` → a notification."""
    runtime.stop()
    stopped = _notifications(
        container, category=NotificationCategory.PLATFORM_STOPPED
    )
    assert len(stopped) == 1


# ── Business / recommendations (analyze orchestration) ──────────────────────
def test_rule_evaluation_notification(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A completed rule evaluation becomes a business-rule notification."""
    _feed_and_analyze(runtime)
    triggered = _notifications(
        container, category=NotificationCategory.BUSINESS_RULE_TRIGGERED
    )
    assert len(triggered) >= 1


def test_recommendation_notification(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A produced recommendation report becomes a recommendation notification."""
    _feed_and_analyze(runtime)
    recs = _notifications(
        container, category=NotificationCategory.RECOMMENDATION
    ) + _notifications(
        container, category=NotificationCategory.HIGH_SEVERITY_RECOMMENDATION
    )
    assert len(recs) >= 1


# ── Health supervision ──────────────────────────────────────────────────────
def test_runtime_health_notification(
    runtime: PlatformRuntime,
    container: ProcessingContainer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unhealthy health pass publishes ``RuntimeHealthChecked`` → crash alert."""
    supervisor = runtime.health_supervisor

    def _unhealthy_processing(now: object) -> ComponentHealth:
        return ComponentHealth(
            "processing", ComponentStatus.UNHEALTHY, "pipeline down", now  # type: ignore[arg-type]
        )

    monkeypatch.setattr(supervisor, "_check_processing", _unhealthy_processing)
    runtime.health()

    crashed = _notifications(
        container, category=NotificationCategory.RUNTIME_CRASHED
    )
    assert len(crashed) >= 1


def test_camera_state_notification(
    runtime: PlatformRuntime,
    container: ProcessingContainer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A camera health transition publishes ``CameraHealthChanged`` → offline alert."""
    supervisor = runtime.health_supervisor

    def _offline_cameras(now: object) -> ComponentHealth:
        return ComponentHealth(
            "cameras", ComponentStatus.UNHEALTHY, "camera offline", now  # type: ignore[arg-type]
        )

    monkeypatch.setattr(supervisor, "_check_cameras", _offline_cameras)
    runtime.health()

    offline = _notifications(
        container, category=NotificationCategory.CAMERA_OFFLINE
    )
    assert len(offline) >= 1


def test_processing_state_notification(
    runtime: PlatformRuntime,
    container: ProcessingContainer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A processing transition publishes ``ProcessingHealthChanged`` → congestion."""
    supervisor = runtime.health_supervisor

    def _degraded_processing(now: object) -> ComponentHealth:
        return ComponentHealth(
            "processing", ComponentStatus.DEGRADED, "queue backlog", now  # type: ignore[arg-type]
        )

    monkeypatch.setattr(supervisor, "_check_processing", _degraded_processing)
    runtime.health()

    congestion = _notifications(
        container, category=NotificationCategory.QUEUE_CONGESTION
    )
    assert len(congestion) >= 1


# ── Video analysis completion (event reaches the engine off the bus) ────────
def test_video_analysis_completion_notification(
    runtime: PlatformRuntime, container: ProcessingContainer
) -> None:
    """A ``VideoAnalysisCompleted`` event becomes a video-finished notification."""
    runtime.event_bus.publish(
        VideoAnalysisCompleted(
            source="video_analysis",
            video_id="v-1",
            project_id="p-1",
            original_filename="clip.mp4",
            status="completed",
            frames_processed=42,
            events_published=7,
        )
    )
    finished = _notifications(
        container, category=NotificationCategory.VIDEO_ANALYSIS_FINISHED
    )
    assert len(finished) == 1
    assert finished[0].source_event_type == "video_analysis.completed"


# ── Lifecycle / subscription management ─────────────────────────────────────
def test_runtime_lifecycle_manages_the_engine(
    container: ProcessingContainer,
) -> None:
    """The engine starts with the runtime and stops (unsubscribes) with it."""
    rt = PlatformRuntime(
        runtime_config(),
        processing_container=container,
        notification_runner=InlineDispatchRunner(),
    ).start()
    engine = rt.notification_engine
    assert engine.is_running is True
    assert rt.is_running is True

    rt.stop()
    assert engine.is_running is False
    # Both lifecycle notifications were captured across the start/stop cycle.
    assert _notifications(
        container, category=NotificationCategory.PLATFORM_STARTED
    )
    assert _notifications(
        container, category=NotificationCategory.PLATFORM_STOPPED
    )


def test_engine_subscribes_once_and_unsubscribes_cleanly(
    runtime: PlatformRuntime,
) -> None:
    """The engine holds exactly one handler per event type, released on stop."""
    bus = runtime.event_bus
    engine = runtime.notification_engine
    for event_type in SUBSCRIBED_EVENT_TYPES:
        assert len(bus.get_subscribers(event_type)) == 1

    engine.stop()
    for event_type in SUBSCRIBED_EVENT_TYPES:
        assert bus.get_subscribers(event_type) == []


def test_duplicate_subscription_prevention(runtime: PlatformRuntime) -> None:
    """Calling ``start`` again never adds a second handler for any event type."""
    bus = runtime.event_bus
    engine = runtime.notification_engine
    engine.start()
    engine.start()
    for event_type in SUBSCRIBED_EVENT_TYPES:
        assert len(bus.get_subscribers(event_type)) == 1
