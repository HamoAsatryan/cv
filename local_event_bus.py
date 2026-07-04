"""
local_event_bus.py
-------------------
Implementation of the EventBus interface using in-process dispatch.
"""

from __future__ import annotations
from event_bus import EventBus
from typing import Callable, Dict, List, TypeVar

T = TypeVar('T')

class LocalEventBus(EventBus):
    """
    Concrete implementation of the EventBus interface using in-process dispatching.
    Events are published and subscribed to within the same process.
    """
    
    def __init__(self):
        self._subscribers: Dict[str, List[Callable[[T], None]]] = {}
    
    def publish(self, event: T) -> None:
        """
        Publish an event to all subscribed listeners.
        
        Args:
            event: The event to be published.
        """
        event_type = event.event_type
        if event_type not in self._subscribers:
            return
            
        for callback in self._subscribers[event_type]:
            try:
                callback(event)
            except Exception as e:
                # Log error but continue processing other callbacks
                pass
    
    def subscribe(self, event_type: str, callback: Callable[[T], None]) -> None:
        """
        Subscribe to events of a specific type.
        
        Args:
            event_type: The type of event to subscribe to.
            callback: The callback function to be called when the event is published.
        """
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
            
        self._subscribers[event_type].append(callback)
    
    def unsubscribe(self, event_type: str, callback: Callable[[T], None]) -> None:
        """
        Unsubscribe from events of a specific type.
        
        Args:
            event_type: The type of event to unsubscribe from.
            callback: The callback function to be removed.
        """
        if event_type in self._subscribers:
            self._subscribers[event_type].remove(callback)
    
    def get_subscribers(self, event_type: str) -> List[Callable[[T], None]]:
        """
        Get a list of callbacks subscribed to a specific event type.
        
        Args:
            event_type: The type of event to get subscribers for.
            
        Returns:
            List of callbacks subscribed to the event type.
        """
        return self._subscribers.get(event_type, [])
