"""
storage/ports/errors.py
------------------------
Domain-level storage exception hierarchy (STORAGE_SYSTEM_DESIGN.md §16).

These exceptions keep storage failures backend-agnostic: callers catch
``StorageError`` (or a specific subclass), never a driver exception such as
``sqlite3.Error``. Each concrete adapter is responsible for translating its
driver's exceptions into this hierarchy at its boundary, so nothing above the
adapter layer imports a database driver.

Hierarchy::

    StorageError                     (base — all storage failures)
    ├── ConnectionError              (cannot reach/open the backend)
    ├── WriteError                   (insert/commit failed)
    │   └── IntegrityError           (constraint/duplicate conflict)
    ├── ReadError                    (query/get failed)
    ├── SerializationError           (serialize/deserialize failed)
    ├── MigrationError               (schema migration failed)
    └── TransientError               (retryable: lock timeout, temporary I/O)
"""

from __future__ import annotations


class StorageError(Exception):
    """Base class for every failure raised by the Storage System."""


class ConnectionError(StorageError):
    """The backend could not be reached or opened."""


class WriteError(StorageError):
    """An insert or commit failed."""


class IntegrityError(WriteError):
    """A constraint or duplicate-key conflict occurred during a write."""


class ReadError(StorageError):
    """A query or point lookup failed."""


class SerializationError(StorageError):
    """An event could not be serialized or deserialized."""


class MigrationError(StorageError):
    """A schema creation or migration step failed."""


class TransientError(StorageError):
    """A retryable failure (e.g. lock timeout, temporary I/O error)."""


__all__ = [
    "StorageError",
    "ConnectionError",
    "WriteError",
    "IntegrityError",
    "ReadError",
    "SerializationError",
    "MigrationError",
    "TransientError",
]
