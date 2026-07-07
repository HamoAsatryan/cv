"""
notifications/providers/email.py
--------------------------------
The email delivery provider — sends a message over SMTP.

The provider builds a standard-library :class:`email.message.EmailMessage`
(HTML with a plain-text fallback when the body is HTML, otherwise plain text)
and transmits it through an injected SMTP connection factory. The factory seam
is what lets tests substitute an in-memory fake for a real
:class:`smtplib.SMTP`, so no network is touched under test. Any SMTP or socket
failure is surfaced as a :class:`~notifications.errors.DeliveryError`.
"""

from __future__ import annotations

import smtplib
from collections.abc import Callable
from email.message import EmailMessage

from notifications.config import SmtpConfig
from notifications.domain import (
    NotificationChannel,
    RenderedMessage,
    TemplateFormat,
)
from notifications.errors import DeliveryError
from notifications.ports import NotificationProvider, ProviderInfo

#: A factory that opens a new SMTP connection (injected for testability).
SmtpFactory = Callable[[], smtplib.SMTP]


def _default_smtp_factory(config: SmtpConfig) -> SmtpFactory:
    def factory() -> smtplib.SMTP:
        return smtplib.SMTP(
            host=config.host, port=config.port, timeout=config.timeout_seconds
        )

    return factory


class EmailProvider(NotificationProvider):
    """
    Delivers notifications over SMTP.

    Args:
        config: The SMTP host / credentials / recipients.
        smtp_factory: An optional factory that opens an SMTP connection
            (defaults to a real :class:`smtplib.SMTP`). Injected in tests.
    """

    def __init__(
        self, config: SmtpConfig, *, smtp_factory: SmtpFactory | None = None
    ) -> None:
        self._config = config
        self._smtp_factory = (
            smtp_factory
            if smtp_factory is not None
            else _default_smtp_factory(config)
        )

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            provider_id="email",
            channel=NotificationChannel.EMAIL,
            description=f"SMTP to {self._config.host}:{self._config.port}",
        )

    def _build_message(self, message: RenderedMessage) -> EmailMessage:
        email = EmailMessage()
        email["Subject"] = message.subject
        email["From"] = self._config.sender
        email["To"] = ", ".join(self._config.recipients)
        if message.body_format is TemplateFormat.HTML:
            email.set_content(
                "This message requires an HTML-capable email client."
            )
            email.add_alternative(message.body, subtype="html")
        else:
            email.set_content(message.body)
        return email

    def deliver(self, message: RenderedMessage) -> str:
        email = self._build_message(message)
        try:
            server = self._smtp_factory()
            try:
                if self._config.use_tls:
                    server.starttls()
                if self._config.username is not None:
                    server.login(
                        self._config.username, self._config.password or ""
                    )
                server.send_message(email)
            finally:
                server.quit()
        except (OSError, smtplib.SMTPException) as exc:
            raise DeliveryError(f"email delivery failed: {exc}") from exc
        return f"sent to {len(self._config.recipients)} recipient(s)"


__all__ = ["EmailProvider", "SmtpFactory"]
