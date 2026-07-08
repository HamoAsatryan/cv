"""
runtime/notifications.py
------------------------
Runtime wiring for the Notification & Automation Platform's event-driven engine.

This is the Runtime layer's single seam onto the frozen Notification Platform. It
composes a lifecycle-managed :class:`~notifications.engine.NotificationEngine`
that persists to the **same database** the runtime already owns (the identity /
tenancy database behind the processing container) and subscribes to the **same
shared event bus** every subsystem publishes onto — so a platform event emitted
anywhere (a rule evaluation, a recommendation, a health change, a finished video
analysis, startup / shutdown) reaches the engine purely off the bus, with no
polling.

It constructs nothing itself beyond delegating to the Phase-1 factory
(:func:`~notifications.factory.build_notification_engine_over_database`); it only
adds the two things the runtime knows and the factory does not: the concrete
database to persist through and, when the runtime creates its schema, the
idempotent creation of the notification tables alongside the identity ones.
"""

from __future__ import annotations

import logging

# Registers the notifications / delivery-attempt / template tables on the shared
# Base metadata, so ``database.create_all`` creates them next to identity's.
import notifications.orm  # noqa: F401
from event_bus import EventBus
from notifications.config import NotificationConfig
from notifications.dispatcher import DispatchRunner
from notifications.engine import NotificationEngine
from notifications.factory import build_notification_engine_over_database
from processing.api.container import ProcessingContainer

logger = logging.getLogger(__name__)


def build_runtime_notification_engine(
    *,
    processing: ProcessingContainer,
    bus: EventBus,
    config: NotificationConfig,
    runner: DispatchRunner | None = None,
    create_schema: bool = True,
) -> NotificationEngine:
    """
    Compose the runtime's :class:`NotificationEngine` (not yet started).

    Args:
        processing: The processing container whose identity database and clock
            the engine persists and stamps through.
        bus: The shared event bus the engine subscribes to on :meth:`start`.
        config: The notification configuration (providers + routing + retry).
        runner: The dispatch runner. ``None`` (the default) lets the factory use
            a background worker; tests inject an
            :class:`~notifications.dispatcher.InlineDispatchRunner`.
        create_schema: When ``True`` (matching the runtime's own schema policy),
            idempotently create the notification tables before returning, so the
            engine's journal can persist to the shared database immediately.

    Returns:
        The composed engine (call :meth:`~notifications.engine.NotificationEngine.start`
        to subscribe it to the bus).
    """
    database = processing.identity.components.database
    if create_schema:
        # Idempotent: only the not-yet-created notification tables are added.
        database.create_all()
    return build_notification_engine_over_database(
        bus=bus,
        database=database,
        clock=processing.identity.clock,
        config=config,
        runner=runner,
    )


__all__ = ["build_runtime_notification_engine"]
