"""
storage/sqlite/sqlite_repository.py
-----------------------------------
The first concrete ``EventRepository`` adapter, backed by SQLite
(STORAGE_SYSTEM_DESIGN.md §6, §7, §12–§19).

``SQLiteEventRepository`` implements the backend-neutral repository contract on
top of small infrastructure collaborators (SRP, §6):

* :class:`~storage.sqlite.connection.SQLiteConnectionManager` — connections,
  PRAGMAs, threading model, transaction scopes.
* :mod:`storage.sqlite.schema` + :mod:`storage.sqlite.migrations` — schema
  creation and forward-only versioning.
* :class:`~storage.sqlite.mapper.EventRowMapper` — row ⇄ ``Event`` via the
  :class:`~storage.serialization.serializer.EventSerializer`.

Behavioral guarantees honoured (LSP, §5, §23):

* **Idempotent** ``save`` and duplicate-tolerant ``save_many`` via
  ``INSERT OR IGNORE`` keyed on ``event_id`` (§12).
* **Atomic** ``save_many`` — one transaction, all-or-nothing (§14, §15).
* **Deterministic ordering** — reads and replay order by
  ``(timestamp_utc, event_id)`` (§10, §13).
* **Bounded-memory** ``stream`` — a lazy cursor, never a full-table load (§18).
* **Domain-typed errors** — every ``sqlite3.Error`` is translated to the
  ``storage.ports.errors`` hierarchy; transient lock errors are retried with
  bounded exponential backoff (§16).
* **Corruption-safe reads** — a record that fails to deserialize is skipped
  (with a warning) during scans so one bad row never breaks replay/analytics;
  a point ``get`` of a corrupt row raises ``ReadError`` (§16, §17).
* **Thread-safe** — inherited from the connection manager (§19).
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, TypeVar
from uuid import UUID

from event import Event
from event_bus import EventBus

from storage.ports.errors import (
    IntegrityError,
    ReadError,
    SerializationError,
    StorageError,
    TransientError,
    WriteError,
)
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import EventQuery, Page, SortOrder
from storage.serialization.json_serializer import JsonEventSerializer
from storage.serialization.serializer import EventSerializer
from storage.sqlite.connection import SQLiteConnectionManager
from storage.sqlite.mapper import EventRowMapper
from storage.sqlite.migrations import run_migrations

logger = logging.getLogger(__name__)

_T = TypeVar("_T")

_ROW_COLUMNS = (
    "event_id, event_type, source, timestamp_utc, "
    "payload, metadata, schema_version"
)

_INSERT_SQL = """
INSERT OR IGNORE INTO events
    (event_id, event_type, source, timestamp_utc, payload, metadata,
     schema_version, ingested_at_utc, sequence)
VALUES
    (:event_id, :event_type, :source, :timestamp_utc, :payload, :metadata,
     :schema_version, :ingested_at_utc,
     (SELECT COALESCE(MAX(sequence), 0) + 1 FROM events))
""".strip()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteEventRepository(EventRepository):
    """
    SQLite-backed :class:`~storage.ports.event_repository.EventRepository`.

    Args:
        path: Database file path, or ``":memory:"`` for an in-memory store.
        serializer: Event serializer. Defaults to :class:`JsonEventSerializer`,
            the canonical JSON serializer that reuses ``Event.to_dict`` /
            ``from_dict``.
        busy_timeout_ms: Driver wait on a locked database (§6).
        max_retries: Maximum retries for transient (lock/busy) failures (§16).
        retry_backoff_s: Base delay for exponential backoff between retries.
        foreign_keys: Enable ``PRAGMA foreign_keys`` (§6).

    Raises:
        ConnectionError: The database could not be opened/configured.
        MigrationError: The schema could not be created or migrated.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        serializer: Optional[EventSerializer] = None,
        busy_timeout_ms: int = 5000,
        max_retries: int = 5,
        retry_backoff_s: float = 0.05,
        foreign_keys: bool = True,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")
        if retry_backoff_s < 0:
            raise ValueError("retry_backoff_s must be non-negative")
        self._max_retries = int(max_retries)
        self._retry_backoff_s = float(retry_backoff_s)
        self._serializer: EventSerializer = serializer or JsonEventSerializer()
        self._mapper = EventRowMapper(self._serializer)
        self._connections = SQLiteConnectionManager(
            path,
            busy_timeout_ms=busy_timeout_ms,
            foreign_keys=foreign_keys,
        )
        self._closed = False
        self._schema_version = run_migrations(self._connections)

    @property
    def schema_version(self) -> int:
        """The schema version currently applied to the database."""
        return self._schema_version

    # ── Writes ────────────────────────────────────────────────────────────
    def save(self, event: Event) -> UUID:
        self._ensure_open()
        params = self._mapper.to_parameters(event, ingested_at_utc=_now_iso())

        def _do() -> None:
            with self._connections.transaction() as conn:
                conn.execute(_INSERT_SQL, params)

        self._run_write("save", _do)
        return event.event_id

    def save_many(self, events: Iterable[Event]) -> int:
        self._ensure_open()
        ingested_at = _now_iso()
        # Serialize eagerly and outside the transaction: a serialization failure
        # is a domain error that must abort the whole batch before any write
        # (all-or-nothing, §14) and must surface as SerializationError, not be
        # retried as a transient fault.
        params_list = [
            self._mapper.to_parameters(event, ingested_at_utc=ingested_at)
            for event in events
        ]
        if not params_list:
            return 0

        def _do() -> int:
            written = 0
            with self._connections.transaction() as conn:
                for params in params_list:
                    cursor = conn.execute(_INSERT_SQL, params)
                    written += cursor.rowcount
            return written

        return self._run_write("save_many", _do)

    # ── Point reads ───────────────────────────────────────────────────────
    def get(self, event_id: UUID) -> Optional[Event]:
        self._ensure_open()

        def _do() -> Optional[sqlite3.Row]:
            conn = self._connections.connection()
            row: Optional[sqlite3.Row] = conn.execute(
                f"SELECT {_ROW_COLUMNS} FROM events WHERE event_id = ?",
                (str(event_id),),
            ).fetchone()
            return row

        row = self._run_read("get", _do)
        if row is None:
            return None
        try:
            return self._mapper.to_event(row)
        except SerializationError as exc:
            raise ReadError(
                f"get failed: corrupted record for {event_id}: {exc}"
            ) from exc

    def exists(self, event_id: UUID) -> bool:
        self._ensure_open()

        def _do() -> bool:
            conn = self._connections.connection()
            row = conn.execute(
                "SELECT 1 FROM events WHERE event_id = ? LIMIT 1",
                (str(event_id),),
            ).fetchone()
            return row is not None

        return self._run_read("exists", _do)

    # ── Filtered reads ────────────────────────────────────────────────────
    def query(self, query: EventQuery) -> Page[Event]:
        self._ensure_open()
        total = self.count(query)
        where, params = _build_filters(query)
        order = _order_clause(query)
        limit_sql, limit_params = _limit_clause(query)
        sql = f"SELECT {_ROW_COLUMNS} FROM events{where}{order}{limit_sql}"

        def _do() -> list[sqlite3.Row]:
            conn = self._connections.connection()
            return conn.execute(sql, [*params, *limit_params]).fetchall()

        rows = self._run_read("query", _do)
        items = self._deserialize_rows(rows)
        return Page(
            items=items,
            total=total,
            limit=query.limit,
            offset=query.offset,
        )

    def stream(self, query: EventQuery) -> Iterator[Event]:
        self._ensure_open()
        where, params = _build_filters(query)
        order = _order_clause(query)
        limit_sql, limit_params = _limit_clause(query)
        sql = f"SELECT {_ROW_COLUMNS} FROM events{where}{order}{limit_sql}"
        return self._iter_rows("stream", sql, [*params, *limit_params])

    def count(self, query: EventQuery) -> int:
        self._ensure_open()
        where, params = _build_filters(query)

        def _do() -> int:
            conn = self._connections.connection()
            row = conn.execute(
                f"SELECT COUNT(*) FROM events{where}", params
            ).fetchone()
            return int(row[0])

        return self._run_read("count", _do)

    # ── Replay ────────────────────────────────────────────────────────────
    def replay(
        self,
        query: EventQuery,
        bus: EventBus,
        rate: Optional[float] = None,
    ) -> int:
        self._ensure_open()
        if rate is not None and rate <= 0:
            raise ValueError("rate must be positive or None")
        interval = (1.0 / rate) if rate is not None else 0.0
        # Replay is strictly causal-order ascending regardless of the query's
        # own sort (§13), so downstream consumers see original ordering.
        ascending = replace(query, sort=SortOrder.ASCENDING)

        replayed = 0
        for event in self.stream(ascending):
            bus.publish(event)
            replayed += 1
            if interval:
                time.sleep(interval)
        return replayed

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def health_check(self) -> HealthStatus:
        if self._closed:
            return HealthStatus.UNAVAILABLE
        try:
            conn = self._connections.connection()
            conn.execute("SELECT 1").fetchone()
        except (sqlite3.Error, StorageError):
            return HealthStatus.UNAVAILABLE
        return HealthStatus.HEALTHY

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._connections.close()

    # ── Internal helpers ──────────────────────────────────────────────────
    def _ensure_open(self) -> None:
        if self._closed:
            raise StorageError("repository is closed")

    def _run_write(self, op: str, fn: Callable[[], _T]) -> _T:
        return self._run(op, fn, write=True)

    def _run_read(self, op: str, fn: Callable[[], _T]) -> _T:
        return self._run(op, fn, write=False)

    def _run(self, op: str, fn: Callable[[], _T], *, write: bool) -> _T:
        attempt = 0
        while True:
            try:
                return fn()
            except sqlite3.Error as exc:
                error = _translate(exc, op, write=write)
                if (
                    isinstance(error, TransientError)
                    and attempt < self._max_retries
                ):
                    time.sleep(self._retry_backoff_s * (2**attempt))
                    attempt += 1
                    continue
                raise error from exc

    def _deserialize_rows(self, rows: Sequence[sqlite3.Row]) -> list[Event]:
        events: list[Event] = []
        for row in rows:
            try:
                events.append(self._mapper.to_event(row))
            except SerializationError as exc:
                logger.warning(
                    "skipping corrupted event row %s: %s",
                    row["event_id"],
                    exc,
                )
        return events

    def _iter_rows(
        self,
        op: str,
        sql: str,
        params: Sequence[Any],
    ) -> Iterator[Event]:
        def _open() -> sqlite3.Cursor:
            return self._connections.connection().execute(sql, params)

        cursor = self._run_read(op, _open)
        # Iterate the cursor lazily so memory stays bounded (§18); corrupted
        # rows are skipped rather than aborting the whole scan (§16, §17).
        while True:
            try:
                row = cursor.fetchone()
            except sqlite3.Error as exc:
                raise _translate(exc, op, write=False) from exc
            if row is None:
                return
            try:
                yield self._mapper.to_event(row)
            except SerializationError as exc:
                logger.warning(
                    "skipping corrupted event row %s during %s: %s",
                    row["event_id"],
                    op,
                    exc,
                )
                continue


# ── Query translation (backend-local; no SQL leaks past the adapter) ───────
def _iso(value: datetime) -> str:
    return value.isoformat()


def _build_filters(query: EventQuery) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []

    if query.event_types:
        placeholders = ", ".join("?" for _ in query.event_types)
        clauses.append(f"event_type IN ({placeholders})")
        params.extend(query.event_types)

    if query.sources:
        placeholders = ", ".join("?" for _ in query.sources)
        clauses.append(f"source IN ({placeholders})")
        params.extend(query.sources)

    if query.time_from is not None:
        clauses.append("timestamp_utc >= ?")
        params.append(_iso(query.time_from))

    if query.time_to is not None:
        clauses.append("timestamp_utc < ?")
        params.append(_iso(query.time_to))

    if query.correlation_id is not None:
        clauses.append("json_extract(metadata, '$.correlation_id') = ?")
        params.append(query.correlation_id)

    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


def _order_clause(query: EventQuery) -> str:
    direction = "ASC" if query.sort is SortOrder.ASCENDING else "DESC"
    return f" ORDER BY timestamp_utc {direction}, event_id {direction}"


def _limit_clause(query: EventQuery) -> tuple[str, list[Any]]:
    if query.limit is not None:
        return " LIMIT ? OFFSET ?", [query.limit, query.offset]
    if query.offset:
        # SQLite requires a LIMIT to accept an OFFSET; -1 means "no limit".
        return " LIMIT -1 OFFSET ?", [query.offset]
    return "", []


def _translate(exc: sqlite3.Error, op: str, *, write: bool) -> StorageError:
    if isinstance(exc, sqlite3.IntegrityError):
        return IntegrityError(f"{op} failed (integrity): {exc}")
    if isinstance(exc, sqlite3.OperationalError):
        message = str(exc).lower()
        if "locked" in message or "busy" in message:
            return TransientError(f"{op} failed (contention): {exc}")
    if write:
        return WriteError(f"{op} failed: {exc}")
    return ReadError(f"{op} failed: {exc}")


__all__ = ["SQLiteEventRepository"]
