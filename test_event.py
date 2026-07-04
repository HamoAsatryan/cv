"""
test_event.py
-------------
Unit tests for the Event class.
"""

import unittest
from datetime import datetime
from uuid import uuid4
from event import Event


class TestEvent(unittest.TestCase):
    def test_event_creation(self):
        """Test basic event creation."""
        event = Event(
            event_type="test_event",
            source="test_source",
            payload={"key": "value"},
            metadata={"extra": "data"}
        )
        
        self.assertEqual(event.event_id, str(uuid4()))
        self.assertEqual(event.event_type, "test_event")
        self.assertEqual(event.source, "test_source")
        self.assertEqual(event.payload, {"key": "value"})
        self.assertEqual(event.metadata, {"extra": "data"})
        self.assertEqual(event.timestamp, datetime.now().isoformat())
    
    def test_immutable_attributes(self):
        """Test that event attributes are immutable."""
        event = Event(
            event_type="test_event",
            source="test_source",
            payload={"key": "value"},
            metadata={"extra": "data"}
        )
        
        with self.assertRaises(TypeError):
            event.event_type = "new_type"
        
        with self.assertRaises(TypeError):
            event.payload["new_key"] = "new_value"
    
    def test_serialization(self):
        """Test event serialization to JSON."""
        event = Event(
            event_type="test_event",
            source="test_source",
            payload={"key": "value"},
            metadata={"extra": "data"}
        )
        
        json_str = event.to_json()
        deserialized = Event.from_json(json_str)
        
        self.assertEqual(event.event_id, deserialized.event_id)
        self.assertEqual(event.event_type, deserialized.event_type)
        self.assertEqual(event.source, deserialized.source)
        self.assertEqual(event.payload, deserialized.payload)
        self.assertEqual(event.metadata, deserialized.metadata)
        self.assertEqual(event.timestamp, deserialized.timestamp)
    
    def test_payload_validation(self):
        """Test payload validation."""
        event = Event(
            event_type="test_event",
            source="test_source",
            payload={"key": "value"},
            metadata={"extra": "data"}
        )
        
        # Test invalid payload type
        with self.assertRaises(ValueError):
            Event(
                event_type="test_event",
                source="test_source",
                payload="not a dict",
                metadata={"extra": "data"}
            )
        
        # Test invalid metadata type
        with self.assertRaises(ValueError):
            Event(
                event_type="test_event",
                source="test_source",
                payload={"key": "value"},
                metadata="not a dict"
            )


if __name__ == "__main__":
    unittest.main()
