"""
notifications/engine.py
-----------------------
The :class:`NotificationEngine` — the Notification & Automation Platform's
lifecycle-managed, event-driven core.

On :meth:`start` the engine subscribes to the platform's higher-level bus events
(see :mod:`platform_events`); it reacts to each one purely off the bus, with no
polling. For every event it:

1. **translates** the event into zero or more requests (:mod:`notifications.translation`);
2. **routes** each request to providers via the :class:`~notifications.policy.RoutingPolicy`;
3. **renders** a message from the resolved template;
4. **records** the ``CREATED`` notification through the journal; and
5. **dispatches** delivery through a :class:`~notifications.dispatcher.DispatchRunner`
   (off the bus thread at runtime), which applies retry + dead-lettering.

The engine holds no analytics and computes nothing itself — it consumes only the
frozen value objects the upstream layers already produce.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import replace

from event import Event
from event_bus import EventBus
from identity.ports.clock import Clock

from notifications.dispatcher import DeliveryDispatcher, DispatchRunner
from notifications.domain import (
    Notification,
    NotificationCategory,
    NotificationChannel,
    NotificationContext,
    NotificationStatus,
    new_notification_id,
)
from notifications.errors import (
    NotificationConfigurationError,
    NotificationStateError,
)
from notifications.policy import RoutingPolicy
from notifications.ports import NotificationJournal, NotificationProvider, ProviderInfo
from notifications.templates import DEFAULT_CHANNEL_FORMATS, TemplateLibrary
from notifications.translation import NotificationRequest, translate
from platform_events import (
    BusinessRuleEvaluated,
    CameraHealthChanged,
    PlatformStarted,
    PlatformStopped,
    ProcessingHealthChanged,
    RecommendationReported,
    RuntimeHealthChecked,
    VideoAnalysisCompleted,
)

logger = logging.getLogger(__name__)

#: The concrete event types the engine subscribes to on the bus.
SUBSCRIBED_EVENT_TYPES: tuple[type[Event], ...] = (
    BusinessRuleEvaluated,
    RecommendationReported,
    RuntimeHealthChecked,
    CameraHealthChanged,
    ProcessingHealthChanged,
    VideoAnalysisCompleted,
    PlatformStarted,
    PlatformStopped,
)


class NotificationEngine:
    """
    Owns the live, event-driven notification pipeline.

    Args:
        bus: The shared event bus to subscribe to.
        providers: The available providers (one per channel).
        policy: The routing policy (category → providers).
        dispatcher: The retry-aware delivery dispatcher.
        journal: The transactional persistence seam.
        clock: The time source.
        runner: The dispatch runner (inline in tests, threaded at runtime).
    """

    def __init__(
        self,
        *,
        bus: EventBus,
        providers: tuple[NotificationProvider, ...],
        policy: RoutingPolicy,
        dispatcher: DeliveryDispatcher,
        journal: NotificationJournal,
        clock: Clock,
        runner: DispatchRunner,
    ) -> None:
        self._bus = bus
        self._providers = providers
        self._policy = policy
        self._dispatcher = dispatcher
        self._journal = journal
        self._clock = clock
        self._runner = runner
        self._library = TemplateLibrary()
        self._lock = threading.Lock()
        self._running = False

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def start(self) -> "NotificationEngine":
        """Subscribe to the bus and start the dispatch runner (idempotent)."""
        with self._lock:
            if self._running:
                return self
            self._library = TemplateLibrary().with_templates(
                self._journal.load_templates()
            )
            self._runner.start()
            for event_type in SUBSCRIBED_EVENT_TYPES:
                self._bus.subscribe(event_type, self._on_event)
            self._running = True
            logger.info(
                "notification engine started (providers=%s)",
                [p.provider_id for p in self._providers],
            )
            return self

    def stop(self) -> None:
        """Unsubscribe from the bus and stop the dispatch runner (idempotent)."""
        with self._lock:
            if not self._running:
                return
            for event_type in SUBSCRIBED_EVENT_TYPES:
                self._bus.unsubscribe(event_type, self._on_event)
            self._runner.stop()
            self._running = False
            logger.info("notification engine stopped")

    @property
    def is_running(self) -> bool:
        """Whether the engine is subscribed and its runner is live."""
        return self._running

    # ── Introspection ─────────────────────────────────────────────────────
    def provider_infos(self) -> tuple[ProviderInfo, ...]:
        """Return the identity/channel of every configured provider."""
        return tuple(provider.info for provider in self._providers)

    def refresh_templates(self) -> None:
        """Reload operator template overrides from the journal."""
        self._library = TemplateLibrary().with_templates(
            self._journal.load_templates()
        )

    # ── Event handling ────────────────────────────────────────────────────
    def _on_event(self, event: Event) -> None:
        for request in translate(event):
            self._emit(event, request)

    def _emit(self, event: Event, request: NotificationRequest) -> None:
        if not self._policy.should_notify(request.severity):
            return
        for provider in self._policy.providers_for(request.category):
            notification = self._build(event, request, provider)
            self._journal.record(notification)
            self._submit(notification, provider)

    def _submit(
        self, notification: Notification, provider: NotificationProvider
    ) -> None:
        def task() -> None:
            self._dispatcher.dispatch(notification, provider)

        self._runner.submit(task)

    def _build(
        self,
        event: Event,
        request: NotificationRequest,
        provider: NotificationProvider,
    ) -> Notification:
        body_format = DEFAULT_CHANNEL_FORMATS[provider.channel]
        template = self._library.resolve(request.category, body_format)
        rendered = template.render(request.context, channel=provider.channel)
        now = self._clock.now()
        return Notification(
            notification_id=new_notification_id(),
            category=request.category,
            severity=request.severity,
            channel=provider.channel,
            subject=rendered.subject,
            body=rendered.body,
            body_format=body_format,
            source=event.source,
            source_event_type=event.event_type,
            metadata=tuple(request.context.variables().items()),
            created_at=now,
            updated_at=now,
        )

    # ── Manual (test) delivery ────────────────────────────────────────────
    def send_now(self, request: NotificationRequest) -> tuple[Notification, ...]:
        """
        Route, render, persist, and *synchronously* deliver ``request``.

        Bypasses the background runner and returns the final notifications (with
        their delivery outcome), which is what the ``POST /notifications/test``
        endpoint needs. Honours the routing policy's minimum-severity filter.
        """
        if not self._policy.should_notify(request.severity):
            return ()
        source_event = Event(
            event_type=f"notification.{request.category.value}",
            source="notifications:test",
        )
        results: list[Notification] = []
        for provider in self._policy.providers_for(request.category):
            notification = self._build(source_event, request, provider)
            self._journal.record(notification)
            results.append(self._dispatcher.dispatch(notification, provider))
        return tuple(results)

    def send_test(
        self, *, channel: NotificationChannel | None = None
    ) -> tuple[Notification, ...]:
        """
        Send a built-in test notification (through ``channel`` or the default).

        When ``channel`` is given and has a configured provider, delivery is
        forced through it; otherwise the ``TEST`` category's normal routing
        applies.
        """
        request = NotificationRequest(
            category=NotificationCategory.TEST,
            severity=self._policy.config.min_severity,
            context=NotificationContext(
                title="Test notification",
                summary="This is a test notification from the platform.",
                occurred_at=self._clock.now(),
            ),
        )
        if channel is None:
            return self.send_now(request)
        provider = self._provider_for(channel)
        if provider is None:
            return self.send_now(request)
        notification = self._build(
            Event(event_type="notification.test", source="notifications:test"),
            request,
            provider,
        )
        self._journal.record(notification)
        return (self._dispatcher.dispatch(notification, provider),)

    def _provider_for(
        self, channel: NotificationChannel
    ) -> NotificationProvider | None:
        for provider in self._providers:
            if provider.channel is channel:
                return provider
        return None

    def send_via(
        self, request: NotificationRequest, channel: NotificationChannel
    ) -> tuple[Notification, ...]:
        """
        Render, persist, and *synchronously* deliver ``request`` through the
        provider for ``channel``.

        When ``channel`` has a configured provider, delivery is forced through
        it (carrying the request's own title / summary / severity); otherwise the
        request falls back to the category's normal policy routing via
        :meth:`send_now`. Honours the routing policy's minimum-severity filter.
        This is the seam the ``POST /notifications/test`` endpoint uses to target
        a specific channel with a caller-supplied message.
        """
        if not self._policy.should_notify(request.severity):
            return ()
        provider = self._provider_for(channel)
        if provider is None:
            return self.send_now(request)
        source_event = Event(
            event_type=f"notification.{request.category.value}",
            source="notifications:test",
        )
        notification = self._build(source_event, request, provider)
        self._journal.record(notification)
        return (self._dispatcher.dispatch(notification, provider),)

    def retry(self, notification: Notification) -> Notification:
        """
        Re-deliver a not-yet-delivered ``notification`` through its channel.

        The notification is reset to a fresh ``CREATED`` delivery cycle and
        dispatched again through its channel's provider (falling back to the
        always-available console provider when the original channel has none),
        reusing the same retry + dead-letter dispatcher. Each transition is
        persisted through the journal as it happens, and the final notification
        (``DELIVERED`` on success, ``DEAD_LETTER`` once retries are exhausted) is
        returned.

        Raises:
            NotificationStateError: The notification was already delivered.
            NotificationConfigurationError: No provider is available to retry.
        """
        if notification.is_delivered:
            raise NotificationStateError(
                "cannot retry a notification that was already delivered"
            )
        provider = self._provider_for(notification.channel) or self._provider_for(
            NotificationChannel.CONSOLE
        )
        if provider is None:
            raise NotificationConfigurationError(
                "no provider available to retry channel "
                f"{notification.channel.value!r}"
            )
        fresh = replace(
            notification,
            status=NotificationStatus.CREATED,
            retry_count=0,
            attempts=(),
            last_error=None,
        )
        return self._dispatcher.dispatch(fresh, provider)


__all__ = ["NotificationEngine", "SUBSCRIBED_EVENT_TYPES"]
