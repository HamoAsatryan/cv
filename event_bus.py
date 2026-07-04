from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TypeVar

from event import Event

E = TypeVar("E", bound=Event)


class EventBus(ABC):
    """
    Abstract EventBus interface.
    """

    @abstractmethod
    def publish(self, event: Event) -> None:
        """
        Publish an event.
        """
        raise NotImplementedError

    @abstractmethod
    def subscribe(
        self,
        event_type: type[E],
        callback: Callable[[E], None],
    ) -> None:
        """
        Subscribe to an event type.
        """
        raise NotImplementedError

    @abstractmethod
    def unsubscribe(
        self,
        event_type: type[E],
        callback: Callable[[E], None],
    ) -> None:
        """
        Remove subscription.
        """
        raise NotImplementedError

    @abstractmethod
    def get_subscribers(
        self,
        event_type: type[E],
    ) -> list[Callable[[E], None]]:
        """
        Return subscribers for an event type.
        """
        raise NotImplementedError
