"""
event_types.py
-------------
Concrete event types for the retail intelligence platform.
Each event type inherits from the base Event class and implements specific payload validation.
"""

from __future__ import annotations
from dataclasses import dataclass
from event import Event
from uuid import uuid4
from datetime import datetime
from typing import Dict, Any


@dataclass(frozen=True)
class EntryEvent(Event):
    """
    Event representing a customer entering the store.
    """
    event_type = "entry"
    
    def __post_init__(self):
        super().__post_init__()
        self._validate_payload()
    
    def _validate_payload(self) -> None:
        """Validate payload structure for EntryEvent."""
        if not isinstance(self.payload.get("track_id"), int):
            raise ValueError("EntryEvent must have an integer track_id")
        if not isinstance(self.payload.get("frame"), int):
            raise ValueError("EntryEvent must have an integer frame number")
        if not isinstance(self.payload.get("time_sec"), (int, float)):
            raise ValueError("EntryEvent must have a numeric time_sec")


@dataclass(frozen=True)
class ExitEvent(Event):
    """
    Event representing a customer exiting the store.
    """
    event_type = "exit"
    
    def __post_init__(self):
        super().__post_init__()
        self._validate_payload()
    
    def _validate_payload(self) -> None:
        """Validate payload structure for ExitEvent."""
        if not isinstance(self.payload.get("track_id"), int):
            raise ValueError("ExitEvent must have an integer track_id")
        if not isinstance(self.payload.get("frame"), int):
            raise ValueError("ExitEvent must have an integer frame number")
        if not isinstance(self.payload.get("time_sec"), (int, float)):
            raise ValueError("ExitEvent must have a numeric time_sec")


@dataclass(frozen=True)
class BoughtEvent(Event):
    """
    Event representing a customer purchase at the cashier.
    """
    event_type = "bought"
    
    def __post_init__(self):
        super().__post_init__()
        self._validate_payload()
    
    def _validate_payload(self) -> None:
        """Validate payload structure for BoughtEvent."""
        if not isinstance(self.payload.get("track_id"), int):
            raise ValueError("BoughtEvent must have an integer track_id")
        if not isinstance(self.payload.get("frame"), int):
            raise ValueError("BoughtEvent must have an integer frame number")
        if not isinstance(self.payload.get("time_sec"), (int, float)):
            raise ValueError("BoughtEvent must have a numeric time_sec")
        if not isinstance(self.payload.get("cashier_seconds"), (int, float)):
            raise ValueError("BoughtEvent must have a numeric cashier_seconds")
