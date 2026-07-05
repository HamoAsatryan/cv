"""
storage.sqlite
--------------
The SQLite backend adapter (STORAGE_SYSTEM_DESIGN.md §6). It is the first — and
so far only — concrete implementation of the ``EventRepository`` port. It is an
isolated sibling package: adding another backend (PostgreSQL, ClickHouse, …)
means adding a new sibling package, never editing this one (Open/Closed, §3).

The public surface is :class:`SQLiteEventRepository`. Its infrastructure
collaborators (connection manager, schema, migrations, mapper) are importable
for testing and advanced wiring but are implementation details of this adapter.
"""

from __future__ import annotations

from storage.sqlite.connection import SQLiteConnectionManager
from storage.sqlite.mapper import EventRowMapper
from storage.sqlite.migrations import Migration, run_migrations
from storage.sqlite.schema import SCHEMA_VERSION
from storage.sqlite.sqlite_repository import SQLiteEventRepository

__all__ = [
    "SQLiteEventRepository",
    "SQLiteConnectionManager",
    "EventRowMapper",
    "Migration",
    "run_migrations",
    "SCHEMA_VERSION",
]
