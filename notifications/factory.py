"""
notifications/factory.py
------------------------
Composition helpers for the Notification & Automation Platform.

These functions are the subsystem's public wiring seam: they assemble the
built-in providers from a :class:`~notifications.config.NotificationConfig`, and
compose a fully-wired :class:`~notifications.engine.NotificationEngine` on a
shared event bus. Consumers (the REST API, the runtime integration, tests) build
the engine through these helpers and never construct the concrete collaborators
directly, so new providers or a new dispatch strategy require no consumer change.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Optional

import httpx

from event_bus import EventBus
from identity.infrastructure.database import Database
from identity.ports.clock import Clock

from notifications.config import NotificationConfig
from notifications.dispatcher import (
    DeliveryDispatcher,
    DispatchRunner,
    ThreadedDispatchRunner,
)
from notifications.domain import NotificationChannel
from notifications.engine import NotificationEngine
from notifications.journal import SqlNotificationJournal
from notifications.policy import RoutingPolicy
from notifications.ports import NotificationJournal, NotificationProvider
from notifications.providers import (
    ConsoleProvider,
    EmailProvider,
    SmtpFactory,
    TelegramProvider,
    WebhookProvider,
)


def build_default_providers(
    config: Optional[NotificationConfig] = None,
    *,
    webhook_client: httpx.Client | None = None,
    telegram_client: httpx.Client | None = None,
    smtp_factory: SmtpFactory | None = None,
) -> tuple[NotificationProvider, ...]:
    """
    Build the providers enabled by ``config``.

    The console provider is always built (the routing fallback). Each other
    provider is built only when its config section is present. The optional
    client / factory seams let tests inject a local ASGI transport or a fake
    SMTP connection without touching the network.
    """
    cfg = config if config is not None else NotificationConfig()
    providers: list[NotificationProvider] = [ConsoleProvider(cfg.console)]
    if cfg.webhook is not None:
        providers.append(WebhookProvider(cfg.webhook, client=webhook_client))
    if cfg.smtp is not None:
        providers.append(EmailProvider(cfg.smtp, smtp_factory=smtp_factory))
    if cfg.telegram is not None:
        providers.append(TelegramProvider(cfg.telegram, client=telegram_client))
    return tuple(providers)


def build_notification_engine(
    *,
    bus: EventBus,
    journal: NotificationJournal,
    clock: Clock,
    config: Optional[NotificationConfig] = None,
    providers: Optional[tuple[NotificationProvider, ...]] = None,
    runner: Optional[DispatchRunner] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> NotificationEngine:
    """
    Compose a :class:`NotificationEngine` (not yet started).

    Args:
        bus: The shared event bus the engine subscribes to.
        journal: The transactional persistence seam.
        clock: The time source.
        config: The notification configuration (defaults to all-defaults).
        providers: Pre-built providers to adopt (defaults to the configured
            built-ins).
        runner: The dispatch runner (defaults to a background worker; tests pass
            an :class:`~notifications.dispatcher.InlineDispatchRunner`).
        sleep: The blocking sleep used between retries (injected in tests).

    Returns:
        The composed engine.
    """
    cfg = config if config is not None else NotificationConfig()
    resolved_providers = (
        providers if providers is not None else build_default_providers(cfg)
    )
    provider_map: dict[NotificationChannel, NotificationProvider] = {
        provider.channel: provider for provider in resolved_providers
    }
    policy = RoutingPolicy(cfg.routing, provider_map)
    dispatcher = DeliveryDispatcher(
        retry=cfg.retry, clock=clock, journal=journal, sleep=sleep
    )
    resolved_runner = runner if runner is not None else ThreadedDispatchRunner()
    return NotificationEngine(
        bus=bus,
        providers=resolved_providers,
        policy=policy,
        dispatcher=dispatcher,
        journal=journal,
        clock=clock,
        runner=resolved_runner,
    )


def build_notification_engine_over_database(
    *,
    bus: EventBus,
    database: Database,
    clock: Clock,
    config: Optional[NotificationConfig] = None,
    providers: Optional[tuple[NotificationProvider, ...]] = None,
    runner: Optional[DispatchRunner] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> NotificationEngine:
    """
    Convenience: compose an engine persisting through ``database``.

    Wraps ``database`` in a :class:`~notifications.journal.SqlNotificationJournal`
    and delegates to :func:`build_notification_engine`.
    """
    journal = SqlNotificationJournal(database)
    return build_notification_engine(
        bus=bus,
        journal=journal,
        clock=clock,
        config=config,
        providers=providers,
        runner=runner,
        sleep=sleep,
    )


__all__ = [
    "build_default_providers",
    "build_notification_engine",
    "build_notification_engine_over_database",
]
