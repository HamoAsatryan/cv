"""
storage
-------
Public facade for the Storage System.

Delivered so far (STORAGE_SYSTEM_DESIGN.md §3):

* the storage *abstraction* — the ``EventRepository`` port with its value
  objects (``EventQuery``, ``Page``, ``SortOrder``) and error hierarchy;
* the *serialization* layer — the ``EventSerializer`` port, the backend-neutral
  ``SerializedEvent`` record, the ``EventTypeRegistry``, and the canonical
  ``JsonEventSerializer``;
* the first *backend adapter* — ``SQLiteEventRepository``;
* the *integration adapter* — ``PersistenceBridge``, which subscribes to an
  ``EventBus`` and persists every published event through an
  ``EventRepository``;
* the *composition layer* — the ``StorageFactory`` (config → ``EventRepository``
  by backend name), the backend-neutral ``StorageConfig``, and the
  ``build_storage_stack`` dependency-injection helper that wires a repository to
  an ``EventBus`` for the composition root.

Still to come (later milestones): the PostgreSQL / ClickHouse / Redis / Kafka
adapters (each slots in behind the same abstraction with no architectural
change — register a builder with the factory).

Callers depend on the ``EventRepository`` abstraction, never on a concrete
backend's internals.
"""

from __future__ import annotations

from storage.bridge import (
    BridgeMode,
    BridgeStats,
    OnErrorCallback,
    PersistenceBridge,
    default_bridge_event_types,
)
from storage.factory import (
    DEFAULT_BACKEND,
    DEFAULT_SERIALIZER,
    DEFAULT_SQLITE_PATH,
    BackendBuilder,
    ConfigurationError,
    SerializerBuilder,
    SQLiteOptions,
    StorageConfig,
    StorageFactory,
    StorageStack,
    build_repository,
    build_storage_stack,
)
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
from storage.serialization import (
    CURRENT_SCHEMA_VERSION,
    EventSerializer,
    EventTypeRegistry,
    JsonEventSerializer,
    SerializedEvent,
    default_event_type_registry,
)
from storage.sqlite import SQLiteEventRepository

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
    "EventSerializer",
    "SerializedEvent",
    "EventTypeRegistry",
    "JsonEventSerializer",
    "default_event_type_registry",
    "CURRENT_SCHEMA_VERSION",
    "SQLiteEventRepository",
    "PersistenceBridge",
    "BridgeMode",
    "BridgeStats",
    "OnErrorCallback",
    "default_bridge_event_types",
    "StorageFactory",
    "StorageConfig",
    "SQLiteOptions",
    "StorageStack",
    "ConfigurationError",
    "BackendBuilder",
    "SerializerBuilder",
    "build_repository",
    "build_storage_stack",
    "DEFAULT_BACKEND",
    "DEFAULT_SERIALIZER",
    "DEFAULT_SQLITE_PATH",
]
