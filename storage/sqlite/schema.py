"""
storage/sqlite/schema.py
------------------------
Logical schema for the SQLite backend (STORAGE_SYSTEM_DESIGN.md §8–§10).

This module owns the *definition* of the SQLite tables and indexes and the
schema version they belong to. It contains only DDL text and small helpers; the
forward-only application of these statements is owned by
``storage.sqlite.migrations`` (§8, "migrations are explicit and forward-only").

Design intent (§8):

* One canonical ``events`` table stores the full event. ``payload`` / ``metadata``
  are kept as JSON-text documents so *new event types require no DDL*
  (Open/Closed at the data layer, consistent with ``Event.to_dict()``).
* Identity / type / source / timestamp are denormalized into typed, indexed
  columns for fast filtering and ordered replay.
* A separate ``schema_version`` table records applied migrations, enabling safe
  forward migrations and PostgreSQL portability (§20).
"""

from __future__ import annotations

from typing import Final

#: Version of the SQLite schema produced by the statements in this module. The
#: migration runner records this value once the initial schema is applied.
SCHEMA_VERSION: Final = 1

#: Name of the canonical events table (§9.1).
EVENTS_TABLE: Final = "events"

#: Name of the migration-bookkeeping table (§9.2).
SCHEMA_VERSION_TABLE: Final = "schema_version"

#: DDL for the schema-version bookkeeping table (§9.2). Created first so the
#: migration runner can read/record the applied version.
CREATE_SCHEMA_VERSION_TABLE: Final = f"""
CREATE TABLE IF NOT EXISTS {SCHEMA_VERSION_TABLE} (
    version         INTEGER NOT NULL,
    applied_at_utc  TEXT    NOT NULL,
    description     TEXT    NOT NULL
)
""".strip()

#: DDL for the canonical events table (§9.1).
CREATE_EVENTS_TABLE: Final = f"""
CREATE TABLE IF NOT EXISTS {EVENTS_TABLE} (
    event_id        TEXT    PRIMARY KEY NOT NULL,
    event_type      TEXT    NOT NULL,
    source          TEXT    NOT NULL,
    timestamp_utc   TEXT    NOT NULL,
    payload         TEXT    NOT NULL,
    metadata        TEXT    NOT NULL,
    schema_version  INTEGER NOT NULL,
    ingested_at_utc TEXT    NOT NULL,
    sequence        INTEGER
)
""".strip()

#: Index DDL, chosen from the actual read patterns (§10) — no speculative
#: indexes. Composite indexes lead with the equality-filter column and end with
#: the range/sort column so a single index serves both filter and order.
CREATE_INDEXES: Final = (
    f"CREATE INDEX IF NOT EXISTS idx_events_timestamp "
    f"ON {EVENTS_TABLE} (timestamp_utc)",
    f"CREATE INDEX IF NOT EXISTS idx_events_type_time "
    f"ON {EVENTS_TABLE} (event_type, timestamp_utc)",
    f"CREATE INDEX IF NOT EXISTS idx_events_source_time "
    f"ON {EVENTS_TABLE} (source, timestamp_utc)",
)


def initial_schema_statements() -> tuple[str, ...]:
    """
    Return the ordered DDL statements that build the v1 schema.

    The bookkeeping table is created first, then the events table, then its
    indexes. Every statement uses ``IF NOT EXISTS`` so applying the initial
    schema is idempotent even outside the migration version gate.
    """
    return (
        CREATE_SCHEMA_VERSION_TABLE,
        CREATE_EVENTS_TABLE,
        *CREATE_INDEXES,
    )


__all__ = [
    "SCHEMA_VERSION",
    "EVENTS_TABLE",
    "SCHEMA_VERSION_TABLE",
    "CREATE_SCHEMA_VERSION_TABLE",
    "CREATE_EVENTS_TABLE",
    "CREATE_INDEXES",
    "initial_schema_statements",
]
