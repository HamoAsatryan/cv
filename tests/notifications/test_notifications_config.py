"""Unit tests for the notification configuration value objects."""

from __future__ import annotations

import pytest

from business import Severity
from notifications.config import (
    NotificationConfig,
    RetryConfig,
    RoutingConfig,
    SmtpConfig,
    WebhookConfig,
)
from notifications.domain import NotificationCategory, NotificationChannel


class TestRetryConfig:
    def test_exponential_backoff(self) -> None:
        retry = RetryConfig(
            max_attempts=5,
            base_delay_seconds=1.0,
            backoff_multiplier=2.0,
            max_delay_seconds=100.0,
        )
        assert retry.delay_before_retry(1) == 1.0
        assert retry.delay_before_retry(2) == 2.0
        assert retry.delay_before_retry(3) == 4.0
        assert retry.delay_before_retry(4) == 8.0

    def test_delay_is_capped(self) -> None:
        retry = RetryConfig(
            base_delay_seconds=10.0, backoff_multiplier=10.0, max_delay_seconds=50.0
        )
        assert retry.delay_before_retry(5) == 50.0

    def test_zero_completed_attempts_is_zero_delay(self) -> None:
        assert RetryConfig().delay_before_retry(0) == 0.0

    def test_invalid_max_attempts(self) -> None:
        with pytest.raises(ValueError):
            RetryConfig(max_attempts=0)


class TestProviderConfigValidation:
    def test_webhook_requires_url(self) -> None:
        with pytest.raises(ValueError):
            WebhookConfig(url="")

    def test_smtp_requires_recipients(self) -> None:
        with pytest.raises(ValueError):
            SmtpConfig(host="h", port=25, sender="a@b.c", recipients=())

    def test_smtp_port_range(self) -> None:
        with pytest.raises(ValueError):
            SmtpConfig(host="h", port=0, sender="a@b.c", recipients=("x@y.z",))


class TestRoutingConfig:
    def test_default_routes_match_spec(self) -> None:
        routing = RoutingConfig()
        assert routing.channels_for(NotificationCategory.QUEUE_CONGESTION) == (
            NotificationChannel.TELEGRAM,
        )
        assert routing.channels_for(NotificationCategory.CAMERA_OFFLINE) == (
            NotificationChannel.EMAIL,
        )
        assert routing.channels_for(NotificationCategory.RUNTIME_CRASHED) == (
            NotificationChannel.WEBHOOK,
        )
        assert routing.channels_for(
            NotificationCategory.HIGH_SEVERITY_RECOMMENDATION
        ) == (NotificationChannel.TELEGRAM,)
        assert routing.channels_for(
            NotificationCategory.VIDEO_ANALYSIS_FINISHED
        ) == (NotificationChannel.WEBHOOK,)
        assert routing.channels_for(
            NotificationCategory.BUSINESS_RULE_FAILURE
        ) == (NotificationChannel.CONSOLE,)

    def test_unrouted_category_returns_empty(self) -> None:
        routing = RoutingConfig(routes=())
        assert routing.channels_for(NotificationCategory.TEST) == ()

    def test_duplicate_route_rejected(self) -> None:
        with pytest.raises(ValueError):
            RoutingConfig(
                routes=(
                    (NotificationCategory.TEST, (NotificationChannel.CONSOLE,)),
                    (NotificationCategory.TEST, (NotificationChannel.EMAIL,)),
                )
            )

    def test_min_severity_default_is_info(self) -> None:
        assert RoutingConfig().min_severity is Severity.INFO


def test_default_config_has_console_only() -> None:
    config = NotificationConfig()
    assert config.webhook is None
    assert config.smtp is None
    assert config.telegram is None
