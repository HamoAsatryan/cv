"""
analytics/ports/errors.py
-------------------------
Domain-level analytics exception hierarchy.

The Analytics Engine reads events through the ``EventRepository`` abstraction
(STORAGE_SYSTEM_DESIGN.md §7, §24.9). Storage failures surface as
``storage.ports.errors.StorageError``; the Analytics Engine translates those at
its boundary into this hierarchy so that consumers of analytics (the future
Business Logic Layer, per PLATFORM_ARCHITECTURE §1.5) depend on *analytics*
errors, never on storage/driver errors. This mirrors the way the Storage System
translates ``sqlite3.Error`` into its own domain hierarchy (STORAGE §16) and
keeps the dependency direction pointing inward.

Hierarchy::

    AnalyticsError                 (base — all analytics failures)
    └── DataAccessError            (reading events through the repository failed)
"""

from __future__ import annotations


class AnalyticsError(Exception):
    """Base class for every failure raised by the Analytics Engine."""


class DataAccessError(AnalyticsError):
    """
    Reading events through the ``EventRepository`` failed.

    Raised when the underlying repository raises a ``StorageError`` while an
    analytics computation is gathering the events it needs. The original storage
    error is preserved as the ``__cause__`` so callers can inspect it without
    importing the storage error types.
    """


__all__ = ["AnalyticsError", "DataAccessError"]
