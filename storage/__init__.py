"""
storage
-------
Public facade for the Storage System.

Only the storage *abstraction* is implemented so far: the ``EventRepository``
port plus its value objects and error hierarchy. Concrete backends (SQLite,
PostgreSQL, ClickHouse, Redis, Kafka), the ``PersistenceBridge``, serializers,
and the ``StorageFactory`` are intentionally not part of this delivery
(STORAGE_SYSTEM_DESIGN.md §3).

Callers depend on the abstraction exported here, never on a concrete backend.
"""

from __future__ import annotations

from storage.ports import (
    ConnectionError,
    EventQuery,
    EventRepository,
    HealthStatus,
    IntegrityError,
    MigrationError,
    Page,
    ReadError,
    SerializationError,
    SortOrder,
    StorageError,
    TransientError,
    WriteError,
)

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
