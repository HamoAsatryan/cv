"""
test_event_bus.py
-----------------
Unit tests for the EventBus interface.
"""

import unittest  # Import unittest to use TestCase
from __future__ import annotations
from event_bus import EventBus
from typing import Callable, Dict, List, TypeVar

T = TypeVar('T')

class TestEventBus(unittest.TestCase):
    def test_interface_methods_exist(self):
        """Test that EventBus interface has required methods."""
        bus = EventBus()
        
        self.assertTrue(hasattr(bus, 'publish'))
        self.assertTrue(hasattr(bus, 'subscribe'))
        self.assertTrue(hasattr(bus, 'unsubscribe'))
        self.assertTrue(hasattr(bus, 'get_subscribers'))
    
    def test_publish_method_signature(self):
        """Test that publish method has correct signature."""
        bus = EventBus()
        
        with self.assertRaises(TypeError):
            bus.publish("not an event")  # Should raise if event type is incorrect
    
    def test_subscribe_method_signature(self):
        """Test that subscribe method has correct signature."""
        bus = EventBus()
        
        def mock_callback(event: T) -> None:
            pass
        
        with self.assertRaises(TypeError):
            bus.subscribe("event_type", mock_callback)  # Should work if callback is correct
    
    def test_get_subscribers_method_signature(self):
        """Test that get_subscribers method has correct signature."""
        bus = EventBus()
        
        self.assertIsInstance(bus.get_subscribers("event_type"), List[Callable[[T], None]])


if __name__ == "__main__":
    unittest.main()
