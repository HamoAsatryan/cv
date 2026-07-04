"""
event.py
--------
Base class for all events in the retail intelligence platform.
Provides immutable event objects with unique identifiers, timestamps, and payload validation.
"""

from __future__ import annotations
from dataclasses import dataclass
from uuid import uuid4
from datetime import datetime
from typing import Any, Dict, Optional
import json


@dataclass(frozen=True)
class Event:
    """
    Base class for all events in the system.
    
    Attributes:
        event_id: Unique identifier for the event (UUIDv4)
        event_type: Type of event (e.g., "entry", "exit", "bought")
        timestamp: When the event occurred (datetime object)
        source: Identifier for the source system (e.g., "entrance_camera")
        payload: Event-specific data
        metadata: Additional metadata about the event
    """
    
    event_id: uuid4
    event_type: str
    timestamp: datetime
    source: str
    payload: Dict[str, Any]
    metadata: Dict[str, Any]
    
    def __post_init__(self):
        """Validate event structure upon creation."""
        if not self.event_id:
            self.event_id = uuid4()
        if not self.timestamp:
            self.timestamp = datetime.now()
        if not self.source:
            raise ValueError("Event source must be specified")
        if not isinstance(self.payload, dict):
            raise ValueError("Payload must be a dictionary")
        if not isinstance(self.metadata, dict):
            raise ValueError("Metadata must be a dictionary")
        
        # Validate payload against schema
        self.validate_payload()
    
    def validate_payload(self) -> None:
        """
        Validate event payload against schema.
        This method should be overridden in subclasses with specific validation rules.
        """
        # Placeholder for schema validation
        pass
    
    def to_dict(self) -> Dict[str, Any]:
        """Serialize event to dictionary."""
        return {
            "event_id": str(self.event_id),
            "event_type": self.event_type,
            "timestamp": self.timestamp.isoformat(),
            "source": self.source,
            "payload": self.payload,
            "metadata": self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Event":
        """Deserialize event from dictionary."""
        return cls(
            event_id=uuid4() if data.get("event_id") is None else uuid4(hex=data["event_id"]),
            event_type=data["event_type"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            source=data["source"],
            payload=data["payload"],
            metadata=data["metadata"]
        )
    
    def to_json(self) -> str:
        """Serialize event to JSON string."""
        return json.dumps(self.to_dict(), default=str)
    
    @classmethod
    def from_json(cls, json_str: str) -> "Event":
        """Deserialize event from JSON string."""
        return cls.from_dict(json.loads(json_str))
