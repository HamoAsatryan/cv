"""
storage.serialization
----------------------
Backend-neutral (de)serialization of domain ``Event`` objects for the Storage
System (STORAGE_SYSTEM_DESIGN.md §4.3, §11).

Exposes the ``EventSerializer`` port, the backend-neutral ``SerializedEvent``
record, the ``EventTypeRegistry`` (subclass reconstruction / extension seam),
and the canonical ``JsonEventSerializer`` implementation. This package depends
only on the domain (``Event`` and its concrete types) and the storage error
hierarchy — no database, driver, or backend code.
"""

from __future__ import annotations

from storage.serialization.json_serializer import (
    JsonEventSerializer,
    default_event_type_registry,
)
from storage.serialization.serializer import (
    CURRENT_SCHEMA_VERSION,
    EventSerializer,
    EventTypeRegistry,
    SerializedEvent,
)

__all__ = [
    "EventSerializer",
    "SerializedEvent",
    "EventTypeRegistry",
    "CURRENT_SCHEMA_VERSION",
    "JsonEventSerializer",
    "default_event_type_registry",
]
