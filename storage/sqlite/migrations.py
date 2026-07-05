"""
storage/sqlite/migrations.py
----------------------------
Forward-only schema migration runner for the SQLite backend
(STORAGE_SYSTEM_DESIGN.md §8, §10, §17).

Schema evolution is explicit and forward-only: each migration has a monotonic
``version`` and a set of DDL statements. The runner records applied versions in
the ``schema_version`` table so migrations run exactly once and startup cost is
paid only when the schema is behind (§18 "schema/migrations run once, guarded by
``schema_version``"). Applying migrations is idempotent and safe to call on every
startup.

Any failure is surfaced as :class:`storage.ports.errors.MigrationError` so
callers never see a raw ``sqlite3.Error`` (§16).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Final

from storage.ports.errors import MigrationError
from storage.sqlite.connection import SQLiteConnectionManager
from storage.sqlite.schema import (
    CREATE_SCHEMA_VERSION_TABLE,
    SCHEMA_VERSION,
    SCHEMA_VERSION_TABLE,
    initial_schema_statements,
)


@dataclass(frozen=True, slots=True)
class Migration:
    """
    A single forward-only migration step.

    Attributes:
        version: Monotonic version this migration brings the schema up to.
        description: Human-readable note recorded in ``schema_version``.
        statements: Ordered DDL statements applied atomically for this step.
    """

    version: int
    description: str
    statements: tuple[str, ...]


#: The ordered migration history. New schema changes append a new ``Migration``
#: with the next version; existing entries are never edited (forward-only).
MIGRATIONS: Final[tuple[Migration, ...]] = (
    Migration(
        version=SCHEMA_VERSION,
        description="Initial events + schema_version schema",
        statements=initial_schema_statements(),
    ),
)


def _current_version(conn: sqlite3.Connection) -> int:
    """Return the highest applied schema version, or 0 if none applied yet."""
    row = conn.execute(
        f"SELECT COALESCE(MAX(version), 0) FROM {SCHEMA_VERSION_TABLE}"
    ).fetchone()
    return int(row[0]) if row is not None else 0


def run_migrations(manager: SQLiteConnectionManager) -> int:
    """
    Apply every pending migration in order and return the resulting version.

    The bookkeeping table is ensured first, the current version is read, and
    each migration with a greater version is applied inside its own transaction
    (all statements + the version record commit together, or roll back). Calling
    this when the schema is already current is a cheap no-op.

    Raises:
        MigrationError: The schema could not be created or migrated.
    """
    try:
        conn = manager.connection()
        # Ensure the bookkeeping table exists before reading the version.
        with manager.transaction() as tx:
            tx.execute(CREATE_SCHEMA_VERSION_TABLE)

        current = _current_version(conn)

        for migration in sorted(MIGRATIONS, key=lambda m: m.version):
            if migration.version <= current:
                continue
            with manager.transaction() as tx:
                for statement in migration.statements:
                    tx.execute(statement)
                tx.execute(
                    f"INSERT INTO {SCHEMA_VERSION_TABLE} "
                    f"(version, applied_at_utc, description) VALUES (?, ?, ?)",
                    (
                        migration.version,
                        datetime.now(timezone.utc).isoformat(),
                        migration.description,
                    ),
                )
            current = migration.version

        return current
    except sqlite3.Error as exc:
        raise MigrationError(f"schema migration failed: {exc}") from exc


__all__ = ["Migration", "MIGRATIONS", "run_migrations"]
