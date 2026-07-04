"""
event_types.py
--------------
Concrete event types for the Retail Intelligence Platform.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from event import Event


class EventType(StrEnum):
    """
    Supported platform event types.
    """

    ENTRY = "entry"
    EXIT = "exit"
    PURCHASE = "purchase"


@dataclass(slots=True, frozen=True)
class CVEvent(Event):
    """
    Base class for all Computer Vision events.
    """

    def validate_payload(self) -> None:
        required_fields = {
            "track_id": int,
            "frame": int,
            "time_sec": (int, float),
        }

        for field_name, expected_type in required_fields.items():
            value = self.payload.get(field_name)

            if not isinstance(value, expected_type):
                raise ValueError(
                    f"{field_name} must be of type {expected_type}"
                )


@dataclass(slots=True, frozen=True)
class EntryEvent(CVEvent):
    """
    Customer entered the monitored area.
    """

    event_type: str = EventType.ENTRY


@dataclass(slots=True, frozen=True)
class ExitEvent(CVEvent):
    """
    Customer exited the monitored area.
    """

    event_type: str = EventType.EXIT


@dataclass(slots=True, frozen=True)
class PurchaseEvent(CVEvent):
    """
    Customer completed a purchase.
    """

    event_type: str = EventType.PURCHASE

    def validate_payload(self) -> None:
        super().validate_payload()

        cashier_seconds = self.payload.get("cashier_seconds")

        if not isinstance(cashier_seconds, (int, float)):
            raise ValueError(
                "cashier_seconds must be int or float"
            )
