"""Unit tests for the retry-aware delivery dispatcher and its runners."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from business import Severity
from notifications.config import RetryConfig
from notifications.dispatcher import (
    DeliveryDispatcher,
    InlineDispatchRunner,
    ThreadedDispatchRunner,
)
from notifications.domain import (
    Notification,
    NotificationCategory,
    NotificationChannel,
    NotificationStatus,
    TemplateFormat,
)
from notifications.journal import InMemoryNotificationJournal
from tests.identity.conftest import FakeClock
from tests.notifications.conftest import FlakyProvider, RecordingProvider

UTC = timezone.utc


def _notification() -> Notification:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return Notification(
        notification_id=uuid4(),
        category=NotificationCategory.RUNTIME_CRASHED,
        severity=Severity.CRITICAL,
        channel=NotificationChannel.CONSOLE,
        subject="subject",
        body="body",
        body_format=TemplateFormat.PLAIN,
        source="runtime",
        source_event_type="runtime.health_checked",
        created_at=now,
        updated_at=now,
    )


def _dispatcher(journal: InMemoryNotificationJournal, retry: RetryConfig, sleeps: list[float]) -> DeliveryDispatcher:
    return DeliveryDispatcher(
        retry=retry,
        clock=FakeClock(),
        journal=journal,
        sleep=sleeps.append,
    )


class TestRetryAndDeadLetter:
    def test_succeeds_first_try(self) -> None:
        journal = InMemoryNotificationJournal()
        sleeps: list[float] = []
        provider = RecordingProvider(NotificationChannel.CONSOLE, "console")
        result = _dispatcher(journal, RetryConfig(), sleeps).dispatch(
            _notification(), provider
        )
        assert result.status is NotificationStatus.DELIVERED
        assert result.retry_count == 0
        assert len(result.attempts) == 1
        assert sleeps == []

    def test_retries_then_succeeds(self) -> None:
        journal = InMemoryNotificationJournal()
        sleeps: list[float] = []
        provider = FlakyProvider(fail_times=2)
        retry = RetryConfig(max_attempts=5, base_delay_seconds=1.0, backoff_multiplier=2.0)
        result = _dispatcher(journal, retry, sleeps).dispatch(_notification(), provider)
        assert result.status is NotificationStatus.DELIVERED
        assert len(result.attempts) == 3
        assert result.attempts[-1].is_success
        # Two backoff sleeps preceded the successful third attempt.
        assert sleeps == [1.0, 2.0]

    def test_dead_letters_when_exhausted(self) -> None:
        journal = InMemoryNotificationJournal()
        sleeps: list[float] = []
        provider = FlakyProvider(fail_times=10)
        retry = RetryConfig(max_attempts=3, base_delay_seconds=0.5)
        result = _dispatcher(journal, retry, sleeps).dispatch(_notification(), provider)
        assert result.status is NotificationStatus.DEAD_LETTER
        assert len(result.attempts) == 3
        assert result.last_error is not None
        assert all(not a.is_success for a in result.attempts)
        # No sleep after the final (dead-lettering) attempt.
        assert len(sleeps) == 2

    def test_journal_persists_every_transition(self) -> None:
        journal = InMemoryNotificationJournal()
        provider = FlakyProvider(fail_times=1)
        retry = RetryConfig(max_attempts=3, base_delay_seconds=0.0)
        result = _dispatcher(journal, retry, []).dispatch(_notification(), provider)
        stored = journal.all()
        assert len(stored) == 1
        assert stored[0].notification_id == result.notification_id
        assert stored[0].status is NotificationStatus.DELIVERED


class TestRunners:
    def test_inline_runs_immediately(self) -> None:
        runner = InlineDispatchRunner()
        ran: list[int] = []
        runner.submit(lambda: ran.append(1))
        assert ran == [1]

    def test_threaded_runs_and_drains(self) -> None:
        runner = ThreadedDispatchRunner()
        runner.start()
        results: list[int] = []
        for i in range(5):
            runner.submit(lambda i=i: results.append(i))
        runner.stop()  # joins the worker after draining
        assert sorted(results) == [0, 1, 2, 3, 4]

    def test_threaded_stop_is_idempotent(self) -> None:
        runner = ThreadedDispatchRunner()
        runner.start()
        runner.stop()
        runner.stop()
