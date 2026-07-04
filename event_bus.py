"""
event_bus.py
-------------
Interface for the EventBus in the retail intelligence platform.
Provides a contract for event publishing and subscription.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Callable, Dict, List, TypeVar

T = TypeVar('T')

class EventBus(ABC):
    """
    Interface for an event bus that routes events to subscribers.
    
    This interface defines the contract for publishing events and subscribing
    to specific event types. It does not provide an implementation, only the
    method signatures that must be implemented by concrete event bus classes.
    """
    
    @abstractmethod
    def publish(self, event: T) -> None:
        """
        Publish an event to all subscribed listeners.
        
        Args:
            event: The event to be published.
        """
        pass
    
    @abstractmethod
    def subscribe(self, event_type: str, callback: Callable[[T], None]) -> None:
        """
        Subscribe to events of a specific type.
        
        Args:
            event_type: The type of event to subscribe to.
            callback: The callback function to be called when the event is published.
        """
        pass
    
    @abstractmethod
    def unsubscribe(self, event_type: str, callback: Callable[[T], None]) -> None:
        """
        Unsubscribe from events of a specific type.
        
        Args:
            event_type: The type of event to unsubscribe from.
            callback: The callback function to be removed.
        """
        pass
    
    @abstractmethod
    def get_subscribers(self, event_type: str) -> List[Callable[[T], None]]:
        """
        Get a list of callbacks subscribed to a specific event type.
        
        Args:
            event_type: The type of event to get subscribers for.
            
        Returns:
            List of callbacks subscribed to the event type.
        """
        return []
