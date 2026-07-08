"""
notifications/providers/console.py
----------------------------------
The console delivery provider — the always-available fallback channel.

It writes the rendered message through the standard :mod:`logging` machinery
(never ``print``), so delivery is visible in exactly the same place as the rest
of the platform's operational logs and is trivially captured in tests.
"""

from __future__ import annotations

import logging

from notifications.config import ConsoleConfig
from notifications.domain import NotificationChannel, RenderedMessage
from notifications.ports import NotificationProvider, ProviderInfo


class ConsoleProvider(NotificationProvider):
    """Delivers notifications by logging them (the fallback channel)."""

    def __init__(self, config: ConsoleConfig | None = None) -> None:
        self._config = config if config is not None else ConsoleConfig()
        self._logger = logging.getLogger(self._config.logger_name)

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            provider_id="console",
            channel=NotificationChannel.CONSOLE,
            description="Logs notifications through the standard logger.",
        )

    def deliver(self, message: RenderedMessage) -> str:
        self._logger.info(
            "[notification] %s\n%s", message.subject, message.body
        )
        return "logged to console"


__all__ = ["ConsoleProvider"]
