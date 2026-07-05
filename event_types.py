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


@dataclass(slots=True, frozen=True, kw_only=True)
class CVEvent(Event):
    """
    Base class for all Computer Vision events.

    ``kw_only=True`` is required on every concrete event: the base ``Event``
    declares ``event_type`` / ``source`` as non-default fields, and subclasses
    give ``event_type`` a default. Without keyword-only fields, Python 3.12's
    dataclass ordering rule raises ``TypeError: non-default argument 'source'
    follows default argument``. Making the subclass fields keyword-only removes
    the positional-ordering constraint while preserving the base ``Event`` API
    (which stays positional-compatible), serialization, EventBus dispatch,
    inheritance, and any future event subclasses.
    """

    def validate_payload(self) -> None:
        required_fields: dict[str, type | tuple[type, ...]] = {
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


@dataclass(slots=True, frozen=True, kw_only=True)
class EntryEvent(CVEvent):
    """
    Customer entered the monitored area.
    """

    event_type: str = EventType.ENTRY


@dataclass(slots=True, frozen=True, kw_only=True)
class ExitEvent(CVEvent):
    """
    Customer exited the monitored area.
    """

    event_type: str = EventType.EXIT


@dataclass(slots=True, frozen=True, kw_only=True)
class PurchaseEvent(CVEvent):
    """
    Customer completed a purchase.
    """

    event_type: str = EventType.PURCHASE

    def validate_payload(self) -> None:
        # Explicit two-argument ``super`` is required here: ``@dataclass(
        # slots=True)`` rebuilds the class object, so the zero-argument
        # ``super()`` closure cell points at the pre-slots class and raises
        # ``TypeError: super(type, obj): obj must be an instance or subtype of
        # type`` at runtime. The explicit form binds to the real class.
        super(PurchaseEvent, self).validate_payload()

        cashier_seconds = self.payload.get("cashier_seconds")

        if not isinstance(cashier_seconds, (int, float)):
            raise ValueError(
                "cashier_seconds must be int or float"
            )
