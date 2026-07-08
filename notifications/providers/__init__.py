"""
notifications.providers
------------------------
The built-in :class:`~notifications.ports.NotificationProvider` implementations,
one per channel. Each provider is independent and self-contained; adding a new
channel is a new module here plus a factory line — the engine never changes.
"""

from __future__ import annotations

from notifications.providers.console import ConsoleProvider
from notifications.providers.email import EmailProvider, SmtpFactory
from notifications.providers.telegram import TelegramProvider
from notifications.providers.webhook import WebhookProvider

__all__ = [
    "ConsoleProvider",
    "EmailProvider",
    "SmtpFactory",
    "TelegramProvider",
    "WebhookProvider",
]
