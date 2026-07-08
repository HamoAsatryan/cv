"""
Unit tests for the built-in delivery providers.

SMTP is faked in-memory; the webhook and Telegram providers are exercised
against local ASGI apps reached through :class:`httpx.ASGITransport`, so no
network is touched.
"""

from __future__ import annotations

import logging

import pytest

from notifications.config import SmtpConfig, TelegramConfig, WebhookConfig
from notifications.domain import (
    NotificationChannel,
    RenderedMessage,
    TemplateFormat,
)
from notifications.errors import DeliveryError
from notifications.providers import (
    ConsoleProvider,
    EmailProvider,
    TelegramProvider,
    WebhookProvider,
)
from tests.notifications.conftest import (
    FakeSMTP,
    asgi_client,
    build_telegram_app,
    build_webhook_app,
)


def _message(
    channel: NotificationChannel, fmt: TemplateFormat = TemplateFormat.PLAIN
) -> RenderedMessage:
    return RenderedMessage(
        channel=channel, subject="Subject", body="Body", body_format=fmt
    )


class TestConsoleProvider:
    def test_delivers_via_logging(self, caplog: pytest.LogCaptureFixture) -> None:
        provider = ConsoleProvider()
        with caplog.at_level(logging.INFO, logger="notifications.console"):
            detail = provider.deliver(_message(NotificationChannel.CONSOLE))
        assert "Subject" in caplog.text
        assert detail == "logged to console"
        assert provider.channel is NotificationChannel.CONSOLE


class TestWebhookProvider:
    def test_posts_payload_to_endpoint(self) -> None:
        sink: list[dict[str, object]] = []
        app = build_webhook_app(sink)
        with asgi_client(app, "http://webhook") as client:
            provider = WebhookProvider(
                WebhookConfig(url="http://webhook/hook"), client=client
            )
            detail = provider.deliver(_message(NotificationChannel.WEBHOOK))
        assert sink == [
            {
                "channel": "webhook",
                "subject": "Subject",
                "body": "Body",
                "format": "plain",
            }
        ]
        assert "200" in detail

    def test_non_2xx_raises_delivery_error(self) -> None:
        sink: list[dict[str, object]] = []
        app = build_webhook_app(sink)
        with asgi_client(app, "http://webhook") as client:
            provider = WebhookProvider(
                WebhookConfig(url="http://webhook/fail"), client=client
            )
            with pytest.raises(DeliveryError):
                provider.deliver(_message(NotificationChannel.WEBHOOK))


class TestEmailProvider:
    def test_sends_over_fake_smtp(self) -> None:
        fake = FakeSMTP()
        provider = EmailProvider(
            SmtpConfig(
                host="smtp",
                port=587,
                sender="from@x.io",
                recipients=("a@x.io", "b@x.io"),
                username="user",
                password="pw",
                use_tls=True,
            ),
            smtp_factory=lambda: fake,  # type: ignore[arg-type,return-value]
        )
        detail = provider.deliver(_message(NotificationChannel.EMAIL))
        assert fake.started_tls is True
        assert fake.logged_in == ("user", "pw")
        assert len(fake.sent) == 1
        assert fake.sent[0]["To"] == "a@x.io, b@x.io"
        assert fake.quit_called is True
        assert "2 recipient" in detail

    def test_html_body_adds_alternative(self) -> None:
        fake = FakeSMTP()
        provider = EmailProvider(
            SmtpConfig(
                host="smtp",
                port=25,
                sender="from@x.io",
                recipients=("a@x.io",),
                use_tls=False,
            ),
            smtp_factory=lambda: fake,  # type: ignore[arg-type,return-value]
        )
        provider.deliver(_message(NotificationChannel.EMAIL, TemplateFormat.HTML))
        assert fake.started_tls is False
        assert fake.sent[0].is_multipart()

    def test_smtp_failure_becomes_delivery_error(self) -> None:
        import smtplib

        class BrokenSMTP(FakeSMTP):
            def send_message(self, message: object) -> None:  # type: ignore[override]
                raise smtplib.SMTPException("dead")

        provider = EmailProvider(
            SmtpConfig(
                host="smtp",
                port=25,
                sender="from@x.io",
                recipients=("a@x.io",),
                use_tls=False,
            ),
            smtp_factory=lambda: BrokenSMTP(),  # type: ignore[arg-type,return-value]
        )
        with pytest.raises(DeliveryError):
            provider.deliver(_message(NotificationChannel.EMAIL))


class TestTelegramProvider:
    def test_sends_message(self) -> None:
        sink: list[dict[str, object]] = []
        app = build_telegram_app(sink, ok=True)
        with asgi_client(app, "http://telegram") as client:
            provider = TelegramProvider(
                TelegramConfig(
                    bot_token="123:abc",
                    chat_id="42",
                    api_base_url="http://telegram",
                ),
                client=client,
            )
            detail = provider.deliver(
                _message(NotificationChannel.TELEGRAM, TemplateFormat.MARKDOWN)
            )
        assert len(sink) == 1
        assert sink[0]["chat_id"] == "42"
        assert sink[0]["parse_mode"] == "Markdown"
        assert "42" in detail

    def test_ok_false_raises(self) -> None:
        sink: list[dict[str, object]] = []
        app = build_telegram_app(sink, ok=False)
        with asgi_client(app, "http://telegram") as client:
            provider = TelegramProvider(
                TelegramConfig(
                    bot_token="123:abc",
                    chat_id="42",
                    api_base_url="http://telegram",
                ),
                client=client,
            )
            with pytest.raises(DeliveryError):
                provider.deliver(_message(NotificationChannel.TELEGRAM))
