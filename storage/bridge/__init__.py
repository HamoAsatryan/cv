"""
storage.bridge
--------------
The integration adapter package (STORAGE_SYSTEM_DESIGN.md §4.4, §22).

Exposes :class:`PersistenceBridge`, the single point of contact between the
Event System and the Storage System: it subscribes to an ``EventBus`` and
persists every published ``Event`` through an ``EventRepository``. The package
depends only on the domain (``Event`` / ``EventBus``) and the storage
*abstractions* (``EventRepository`` and the ``StorageError`` hierarchy) — never
on a concrete backend, so it works with any repository implementation.
"""

from __future__ import annotations

from storage.bridge.persistence_bridge import (
    BridgeMode,
    BridgeStats,
    OnErrorCallback,
    PersistenceBridge,
    default_bridge_event_types,
)

__all__ = [
    "PersistenceBridge",
    "BridgeMode",
    "BridgeStats",
    "OnErrorCallback",
    "default_bridge_event_types",
]
