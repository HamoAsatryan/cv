"""
local_event_bus.py
------------------
In-process implementation of the EventBus interface.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import TypeVar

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

    def publish(self, event: Event) -> None:
        """
        Publish an event to all subscribers.
        """

        subscribers = self._subscribers.get(type(event), [])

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

        subscribers = self._subscribers[event_type]

        if callback not in subscribers:
            subscribers.append(callback)

    def unsubscribe(
        self,
        event_type: type[E],
        callback: Callable[[E], None],
    ) -> None:
        """
        Remove callback subscription.
        """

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

        return list(self._subscribers.get(event_type, []))
