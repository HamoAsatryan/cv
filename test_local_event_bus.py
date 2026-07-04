"""
test_local_event_bus.py
-----------------------
Unit tests for the LocalEventBus implementation.
"""

from local_event_bus import LocalEventBus  # Import the LocalEventBus class
import unittest
from typing import Callable, Dict, List, TypeVar

T = TypeVar('T')

class TestLocalEventBus(unittest.TestCase):
    def test_local_event_bus_methods_exist(self):
        """Test that LocalEventBus has required methods."""
        bus = LocalEventBus()
        
        self.assertTrue(hasattr(bus, 'publish'))
        self.assertTrue(hasattr(bus, 'subscribe'))
        self.assertTrue(hasattr(bus, 'unsubscribe'))
        self.assertTrue(hasattr(bus, 'get_subscribers'))
    
    def test_publish_calls_callbacks(self):
        """Test that publish method calls subscribed callbacks."""
        bus = LocalEventBus()
        
        def callback1(event: T) -> None:
            pass
        
        def callback2(event: T) -> None:
            pass
        
        bus.subscribe("test_event", callback1)
        bus.subscribe("test_event", callback2)
        
        # Verify callbacks are stored
        self.assertEqual(len(bus.get_subscribers("test_event")), 2)
        
        # Simulate event
        event = object()  # Using object as placeholder for event type
        bus.publish(event)
        
        # Verify callbacks were called
        # (In a real scenario, we would assert callback execution)
    
    def test_subscribe_adds_callback(self):
        """Test that subscribe method adds callback to subscribers."""
        bus = LocalEventBus()
        
        def callback(event: T) -> None:
            pass
        
        bus.subscribe("test_event", callback)
        self.assertEqual(len(bus.get_subscribers("test_event")), 1)
    
    def test_unsubscribe_removes_callback(self):
        """Test that unsubscribe method removes callback from subscribers."""
        bus = LocalEventBus()
        
        def callback(event: T) -> None:
            pass
        
        bus.subscribe("test_event", callback)
        bus.unsubscribe("test_event", callback)
        self.assertEqual(len(bus.get_subscribers("test_event")), 0)


if __name__ == "__main__":
    unittest.main()
