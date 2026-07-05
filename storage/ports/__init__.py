"""
storage.ports
-------------
The stable core of the Storage System: the ``EventRepository`` abstraction and
its supporting value objects and error hierarchy. Backend adapters depend on
this package; this package depends only on the domain ``Event`` /
``EventBus``.
"""

from __future__ import annotations

from storage.ports.errors import (
    ConnectionError,
    IntegrityError,
    MigrationError,
    ReadError,
    SerializationError,
    StorageError,
    TransientError,
    WriteError,
)
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import EventQuery, Page, SortOrder

__all__ = [
    "EventRepository",
    "HealthStatus",
    "EventQuery",
    "Page",
    "SortOrder",
    "StorageError",
    "ConnectionError",
    "WriteError",
    "IntegrityError",
    "ReadError",
    "SerializationError",
    "MigrationError",
    "TransientError",
]
