"""Unit tests for the notifications domain value objects and aggregate."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from business import Severity
from notifications.domain import (
    DeliveryAttempt,
    DeliveryStatus,
    Notification,
    NotificationCategory,
    NotificationChannel,
    NotificationContext,
    NotificationStatus,
    TemplateFormat,
)

UTC = timezone.utc


def _context() -> NotificationContext:
    return NotificationContext(
        title="Queue congestion",
        summary="The checkout queue is congested.",
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
        severity=Severity.HIGH,
        camera="camera:1",
        project="store-1",
        metrics=(("queue_depth", 12.0), ("avg_wait", 3.5)),
    )


class TestNotificationContext:
    def test_variables_expose_every_template_field(self) -> None:
        variables = _context().variables()
        assert variables["title"] == "Queue congestion"
        assert variables["severity"] == "high"
        assert variables["camera"] == "camera:1"
        assert variables["project"] == "store-1"
        assert "queue_depth=12" in variables["metrics"]
        assert "avg_wait=3.5" in variables["metrics"]

    def test_absent_fields_render_empty(self) -> None:
        variables = NotificationContext(
            title="t", summary="s", occurred_at=datetime(2026, 1, 1, tzinfo=UTC)
        ).variables()
        assert variables["camera"] == ""
        assert variables["rule"] == ""
        assert variables["severity"] == ""

    def test_metrics_sorted_deterministically(self) -> None:
        ctx = NotificationContext(
            title="t",
            summary="s",
            occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
            metrics=(("b", 2.0), ("a", 1.0)),
        )
        assert ctx.metrics == (("a", 1.0), ("b", 2.0))

    def test_naive_time_rejected(self) -> None:
        with pytest.raises(ValueError):
            NotificationContext(title="t", summary="s", occurred_at=datetime(2026, 1, 1))


class TestDeliveryAttempt:
    def test_rejects_non_positive_attempt_number(self) -> None:
        with pytest.raises(ValueError):
            DeliveryAttempt(
                attempt_number=0,
                channel=NotificationChannel.CONSOLE,
                provider_id="console",
                status=DeliveryStatus.SUCCESS,
                detail="ok",
                occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
            )

    def test_success_flag(self) -> None:
        attempt = DeliveryAttempt(
            attempt_number=1,
            channel=NotificationChannel.CONSOLE,
            provider_id="console",
            status=DeliveryStatus.SUCCESS,
            detail="ok",
            occurred_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        assert attempt.is_success


def _notification() -> Notification:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return Notification(
        notification_id=uuid4(),
        category=NotificationCategory.QUEUE_CONGESTION,
        severity=Severity.HIGH,
        channel=NotificationChannel.TELEGRAM,
        subject="Queue congestion",
        body="body",
        body_format=TemplateFormat.MARKDOWN,
        source="runtime",
        source_event_type="processing.health_changed",
        created_at=now,
        updated_at=now,
    )


class TestNotificationLifecycle:
    def test_starts_created(self) -> None:
        assert _notification().status is NotificationStatus.CREATED

    def test_with_attempt_tracks_retry_count(self) -> None:
        now = datetime(2026, 1, 1, tzinfo=UTC)
        notification = _notification()

        def attempt(n: int) -> DeliveryAttempt:
            return DeliveryAttempt(
                attempt_number=n,
                channel=NotificationChannel.TELEGRAM,
                provider_id="telegram",
                status=DeliveryStatus.FAILURE,
                detail="boom",
                occurred_at=now,
            )

        first = notification.with_attempt(attempt(1), now=now)
        assert first.retry_count == 0
        assert len(first.attempts) == 1
        second = first.with_attempt(attempt(2), now=now)
        assert second.retry_count == 1
        assert len(second.attempts) == 2

    def test_mark_delivered(self) -> None:
        now = datetime(2026, 1, 2, tzinfo=UTC)
        delivered = _notification().mark_delivered(now=now)
        assert delivered.is_delivered
        assert delivered.delivered_at == now
        assert delivered.status.is_terminal

    def test_mark_dead_letter_is_terminal(self) -> None:
        dead = _notification().mark_dead_letter("gave up", now=datetime(2026, 1, 2, tzinfo=UTC))
        assert dead.status is NotificationStatus.DEAD_LETTER
        assert dead.status.is_terminal
        assert dead.last_error == "gave up"

    def test_message_projection(self) -> None:
        message = _notification().message()
        assert message.channel is NotificationChannel.TELEGRAM
        assert message.body_format is TemplateFormat.MARKDOWN
