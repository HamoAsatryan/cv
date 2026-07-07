"""
Integration tests for the NotificationEngine.

Wires the real engine + dispatcher + policy + templates + SQLite persistence on
a real in-process event bus, with recording providers for every channel and an
inline runner, then drives it purely by publishing platform events.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from business import Severity
from identity.infrastructure.database import Database
from local_event_bus import LocalEventBus

from notifications.config import NotificationConfig
from notifications.domain import (
    NotificationCategory,
    NotificationChannel,
    NotificationStatus,
)
from notifications.dispatcher import InlineDispatchRunner
from notifications.engine import NotificationEngine
from notifications.factory import build_notification_engine
from notifications.journal import SqlNotificationJournal
from notifications.repository import SqlNotificationRepository
from recommendation import (
    Recommendation,
    RecommendationCategory,
    RecommendationReport,
)
from runtime.models import ComponentHealth, ComponentStatus, HealthReport
from tests.identity.conftest import FakeClock
from tests.notifications.conftest import RecordingProvider
from platform_events import (
    CameraHealthChanged,
    PlatformStarted,
    ProcessingHealthChanged,
    RecommendationReported,
    RuntimeHealthChecked,
)

UTC = timezone.utc
NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def providers() -> dict[NotificationChannel, RecordingProvider]:
    return {
        NotificationChannel.CONSOLE: RecordingProvider(
            NotificationChannel.CONSOLE, "console"
        ),
        NotificationChannel.WEBHOOK: RecordingProvider(
            NotificationChannel.WEBHOOK, "webhook"
        ),
        NotificationChannel.EMAIL: RecordingProvider(
            NotificationChannel.EMAIL, "email"
        ),
        NotificationChannel.TELEGRAM: RecordingProvider(
            NotificationChannel.TELEGRAM, "telegram"
        ),
    }


@pytest.fixture
def engine(
    bus: LocalEventBus,
    database: Database,
    clock: FakeClock,
    providers: dict[NotificationChannel, RecordingProvider],
) -> NotificationEngine:
    engine = build_notification_engine(
        bus=bus,
        journal=SqlNotificationJournal(database),
        clock=clock,
        config=NotificationConfig(),
        providers=tuple(providers.values()),
        runner=InlineDispatchRunner(),
        sleep=lambda _s: None,
    )
    engine.start()
    return engine


def _stored(database: Database) -> list:
    with database.unit_of_work() as uow:
        return SqlNotificationRepository(uow.session).list()


def _recommendation(severity: Severity) -> Recommendation:
    return Recommendation(
        recommendation_id="open_checkout",
        title="Open another checkout",
        description="Reduce the queue",
        severity=severity,
        priority=5,
        category=RecommendationCategory.CHECKOUT,
        confidence=0.9,
        rationale="queue is high",
        supporting_rule_ids=("queue_congestion",),
        created_at=NOW,
    )


class TestEventDrivenDelivery:
    def test_high_severity_recommendation_goes_to_telegram(
        self,
        engine: NotificationEngine,
        bus: LocalEventBus,
        database: Database,
        providers: dict[NotificationChannel, RecordingProvider],
    ) -> None:
        report = RecommendationReport(
            generated_at=NOW, recommendations=(_recommendation(Severity.CRITICAL),)
        )
        bus.publish(RecommendationReported(source="reco", report=report))

        stored = _stored(database)
        assert len(stored) == 1
        assert stored[0].channel is NotificationChannel.TELEGRAM
        assert stored[0].category is NotificationCategory.HIGH_SEVERITY_RECOMMENDATION
        assert stored[0].status is NotificationStatus.DELIVERED
        assert len(providers[NotificationChannel.TELEGRAM].delivered) == 1

    def test_camera_offline_goes_to_email(
        self,
        engine: NotificationEngine,
        bus: LocalEventBus,
        database: Database,
        providers: dict[NotificationChannel, RecordingProvider],
    ) -> None:
        component = ComponentHealth("cameras", ComponentStatus.UNHEALTHY, "offline", NOW)
        bus.publish(CameraHealthChanged(source="runtime", component=component))

        stored = _stored(database)
        assert len(stored) == 1
        assert stored[0].channel is NotificationChannel.EMAIL
        assert len(providers[NotificationChannel.EMAIL].delivered) == 1

    def test_queue_congestion_goes_to_telegram(
        self,
        engine: NotificationEngine,
        bus: LocalEventBus,
        database: Database,
    ) -> None:
        component = ComponentHealth("processing", ComponentStatus.DEGRADED, "backlog", NOW)
        bus.publish(ProcessingHealthChanged(source="runtime", component=component))
        stored = _stored(database)
        assert stored[0].category is NotificationCategory.QUEUE_CONGESTION
        assert stored[0].channel is NotificationChannel.TELEGRAM

    def test_runtime_crash_goes_to_webhook(
        self,
        engine: NotificationEngine,
        bus: LocalEventBus,
        database: Database,
    ) -> None:
        report = HealthReport(
            checked_at=NOW,
            components=(
                ComponentHealth("processing", ComponentStatus.UNHEALTHY, "down", NOW),
            ),
        )
        bus.publish(RuntimeHealthChecked(source="runtime", report=report))
        stored = _stored(database)
        assert stored[0].channel is NotificationChannel.WEBHOOK
        assert stored[0].category is NotificationCategory.RUNTIME_CRASHED

    def test_platform_started_goes_to_console(
        self,
        engine: NotificationEngine,
        bus: LocalEventBus,
        database: Database,
    ) -> None:
        bus.publish(PlatformStarted(source="runtime"))
        stored = _stored(database)
        assert stored[0].channel is NotificationChannel.CONSOLE
        assert stored[0].category is NotificationCategory.PLATFORM_STARTED


class TestLifecycle:
    def test_stop_unsubscribes(
        self,
        engine: NotificationEngine,
        bus: LocalEventBus,
        database: Database,
    ) -> None:
        engine.stop()
        bus.publish(PlatformStarted(source="runtime"))
        assert _stored(database) == []

    def test_min_severity_filter_drops_low(
        self,
        bus: LocalEventBus,
        database: Database,
        clock: FakeClock,
        providers: dict[NotificationChannel, RecordingProvider],
    ) -> None:
        from notifications.config import RoutingConfig

        engine = build_notification_engine(
            bus=bus,
            journal=SqlNotificationJournal(database),
            clock=clock,
            config=NotificationConfig(routing=RoutingConfig(min_severity=Severity.HIGH)),
            providers=tuple(providers.values()),
            runner=InlineDispatchRunner(),
            sleep=lambda _s: None,
        )
        engine.start()
        report = RecommendationReport(
            generated_at=NOW, recommendations=(_recommendation(Severity.LOW),)
        )
        bus.publish(RecommendationReported(source="reco", report=report))
        assert _stored(database) == []


class TestManualDelivery:
    def test_send_test_delivers_and_persists(
        self,
        engine: NotificationEngine,
        database: Database,
        providers: dict[NotificationChannel, RecordingProvider],
    ) -> None:
        results = engine.send_test()
        assert len(results) == 1
        assert results[0].status is NotificationStatus.DELIVERED
        assert results[0].category is NotificationCategory.TEST
        assert len(_stored(database)) == 1

    def test_send_test_forced_channel(
        self,
        engine: NotificationEngine,
        providers: dict[NotificationChannel, RecordingProvider],
    ) -> None:
        results = engine.send_test(channel=NotificationChannel.EMAIL)
        assert results[0].channel is NotificationChannel.EMAIL
        assert len(providers[NotificationChannel.EMAIL].delivered) == 1

    def test_provider_infos(self, engine: NotificationEngine) -> None:
        channels = {info.channel for info in engine.provider_infos()}
        assert channels == {
            NotificationChannel.CONSOLE,
            NotificationChannel.WEBHOOK,
            NotificationChannel.EMAIL,
            NotificationChannel.TELEGRAM,
        }
