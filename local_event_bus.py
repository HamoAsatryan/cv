"""
local_event_bus.py
------------------
In-process implementation of the EventBus interface.
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from typing import TypeVar, cast

from event import Event
from event_bus import EventBus

E = TypeVar("E", bound=Event)

logger = logging.getLogger(__name__)


class LocalEventBus(EventBus):
    """
    Simple in-process EventBus implementation.

    Intended for MVP and local execution.
    """

    def __init__(self) -> None:
        self._subscribers: dict[type[Event], list[Callable[[Event], None]]] = (
            defaultdict(list)
        )
        # Guards ``_subscribers`` so concurrent publish/subscribe/unsubscribe
        # (CV pipeline threads, replay, shutdown) cannot corrupt the registry.
        self._lock = threading.Lock()

    def publish(self, event: Event) -> None:
        """
        Publish an event to all subscribers.
        """

        # Snapshot under the lock, then dispatch outside it: iterating a copy
        # keeps dispatch safe when a handler (re)subscribes, unsubscribes, or
        # re-publishes during delivery, and when another thread mutates the
        # registry concurrently. The lock is never held across callbacks, so a
        # handler that publishes/subscribes cannot deadlock.
        with self._lock:
            subscribers = list(self._subscribers.get(type(event), ()))

        for callback in subscribers:
            try:
                callback(event)
            except Exception:
                logger.exception(
                    "Event handler failed for %s",
                    event.event_type,
                )

    def subscribe(
        self,
        event_type: type[E],
        callback: Callable[[E], None],
    ) -> None:
        """
        Subscribe callback to an event type.
        """

        # ``callback`` is typed for the concrete subtype ``E``; the registry
        # stores base ``Event`` handlers. Dispatch only ever hands the callback
        # an instance of ``event_type`` (an ``E``), so the widening is safe —
        # ``cast`` records that invariant without changing any behaviour.
        widened = cast("Callable[[Event], None]", callback)
        with self._lock:
            subscribers = self._subscribers[event_type]
            if widened not in subscribers:
                subscribers.append(widened)

    def unsubscribe(
        self,
        event_type: type[E],
        callback: Callable[[E], None],
    ) -> None:
        """
        Remove callback subscription.
        """

        with self._lock:
            subscribers = self._subscribers.get(event_type)

            if not subscribers:
                return

            if callback in subscribers:
                subscribers.remove(callback)

            if not subscribers:
                self._subscribers.pop(event_type, None)

    def get_subscribers(
        self,
        event_type: type[E],
    ) -> list[Callable[[E], None]]:
        """
        Return subscribers for an event type.
        """

        with self._lock:
            return list(self._subscribers.get(event_type, []))
