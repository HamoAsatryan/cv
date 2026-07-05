"""
storage/sqlite/connection.py
----------------------------
SQLite connection management for the storage adapter (STORAGE_SYSTEM_DESIGN.md
§6, §15, §17, §19).

``SQLiteConnectionManager`` owns the physical connections and encapsulates every
backend-specific concern that must not leak into the repository:

* **PRAGMAs** (§6): WAL journal, ``synchronous=NORMAL``, ``foreign_keys=ON``,
  ``busy_timeout``, ``temp_store=MEMORY`` — applied to every connection.
* **Threading model** (§19): one connection per thread (``threading.local``) so
  reads run concurrently under WAL, while a single process-wide write lock
  serializes writers (SQLite permits only one writer at a time). This satisfies
  the repository's "safe to call from multiple threads" contract.
* **Transaction scopes** (§15): short, explicit ``BEGIN IMMEDIATE`` /
  ``COMMIT`` / ``ROLLBACK`` critical sections. Autocommit is disabled
  (``isolation_level=None``) so transaction boundaries are fully explicit.
* **In-memory support**: a bare ``:memory:`` database is promoted to a
  shared-cache URI so every thread's connection sees the same store, with a
  keep-alive connection holding it open for the manager's lifetime.
* **Lifecycle** (§17): ``close`` checkpoints the WAL and closes every open
  connection; it is idempotent.

Driver exceptions raised while *opening or configuring* a connection are
translated to :class:`storage.ports.errors.ConnectionError`. Errors raised while
*executing* statements are propagated as raw ``sqlite3.Error`` so the repository
can translate them with the correct read/write context (§16).
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import count
from pathlib import Path

from storage.ports.errors import ConnectionError as StorageConnectionError

#: Generates unique names for distinct in-memory databases so two managers do
#: not accidentally share the same shared-cache store.
_MEMORY_DB_COUNTER = count()


class SQLiteConnectionManager:
    """
    Owns SQLite connections, PRAGMAs, the threading model, and transactions.

    Args:
        path: Filesystem path to the database file, or ``":memory:"`` (or an
            empty string) for a process-local, shared-cache in-memory database.
        busy_timeout_ms: Milliseconds the driver waits on a locked database
            before failing, absorbing writer contention (§6).
        foreign_keys: Whether to enable ``PRAGMA foreign_keys`` (§6). Defaults
            to enabled for referential integrity of future child tables.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        busy_timeout_ms: int = 5000,
        foreign_keys: bool = True,
    ) -> None:
        if busy_timeout_ms < 0:
            raise ValueError("busy_timeout_ms must be non-negative")
        self._busy_timeout_ms = int(busy_timeout_ms)
        self._foreign_keys = bool(foreign_keys)
        # Driver-level wait mirrors busy_timeout so ``connect`` and the initial
        # lock acquisition also honour it.
        self._timeout_s = self._busy_timeout_ms / 1000.0
        self._is_memory, self._dsn, self._uri = self._resolve_dsn(path)

        self._local = threading.local()
        self._write_lock = threading.RLock()
        self._registry_lock = threading.Lock()
        self._connections: list[sqlite3.Connection] = []
        self._closed = False

        # Shared-cache in-memory stores are destroyed when their last connection
        # closes; hold one open for the manager's lifetime.
        self._keepalive: sqlite3.Connection | None = None
        if self._is_memory:
            self._keepalive = self._new_connection()

    # ── DSN resolution ────────────────────────────────────────────────────
    @staticmethod
    def _resolve_dsn(path: str | Path) -> tuple[bool, str, bool]:
        text = str(path)
        if text in ("", ":memory:"):
            name = f"cv_storage_mem_{next(_MEMORY_DB_COUNTER)}"
            return True, f"file:{name}?mode=memory&cache=shared", True
        return False, str(Path(text)), False

    @property
    def is_memory(self) -> bool:
        """Whether this manager backs an in-memory (shared-cache) database."""
        return self._is_memory

    # ── Connection creation / access ──────────────────────────────────────
    def _new_connection(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(
                self._dsn,
                timeout=self._timeout_s,
                uri=self._uri,
                check_same_thread=False,
                isolation_level=None,
            )
        except sqlite3.Error as exc:
            raise StorageConnectionError(
                f"could not open SQLite database {self._dsn!r}: {exc}"
            ) from exc

        conn.row_factory = sqlite3.Row
        try:
            self._apply_pragmas(conn)
        except sqlite3.Error as exc:
            conn.close()
            raise StorageConnectionError(
                f"could not configure SQLite connection: {exc}"
            ) from exc

        with self._registry_lock:
            self._connections.append(conn)
        return conn

    def _apply_pragmas(self, conn: sqlite3.Connection) -> None:
        # WAL is a no-op for in-memory databases (falls back to 'memory'); we
        # still request it so file-backed databases get concurrent readers and
        # better crash recovery (§17).
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute(
            f"PRAGMA foreign_keys={'ON' if self._foreign_keys else 'OFF'}"
        )
        conn.execute(f"PRAGMA busy_timeout={self._busy_timeout_ms}")
        conn.execute("PRAGMA temp_store=MEMORY")

    def connection(self) -> sqlite3.Connection:
        """
        Return this thread's connection, creating it on first use.

        Raises:
            ConnectionError: The manager is closed, or a connection could not
                be opened / configured.
        """
        if self._closed:
            raise StorageConnectionError("connection manager is closed")
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._new_connection()
            self._local.conn = conn
        return conn

    # ── Transaction scope ─────────────────────────────────────────────────
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """
        Open a single write transaction (``BEGIN IMMEDIATE`` … ``COMMIT``).

        The process-wide write lock is held for the duration so writers are
        serialized (SQLite's single-writer model, §19). Any exception inside the
        scope triggers ``ROLLBACK`` and re-raises, so a failed batch is never
        partially committed (§15). ``sqlite3.Error`` from ``BEGIN`` / ``COMMIT``
        propagates for the caller to translate (§16).
        """
        conn = self.connection()
        with self._write_lock:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                self._safe_rollback(conn)
                raise
            else:
                try:
                    conn.execute("COMMIT")
                except sqlite3.Error:
                    self._safe_rollback(conn)
                    raise

    @staticmethod
    def _safe_rollback(conn: sqlite3.Connection) -> None:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            # A rollback failure must not mask the original error.
            pass

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def checkpoint(self) -> None:
        """
        Fold the WAL back into the main database (§17), if applicable.

        A best-effort operation: it is a no-op for in-memory databases and never
        raises (a checkpoint failure must not break shutdown).
        """
        if self._is_memory or self._closed:
            return
        try:
            self.connection().execute("PRAGMA wal_checkpoint(FULL)")
        except (sqlite3.Error, StorageConnectionError):
            pass

    def close(self) -> None:
        """
        Checkpoint and close every open connection. Idempotent (§17).
        """
        if self._closed:
            return
        self.checkpoint()
        self._closed = True
        with self._registry_lock:
            connections = list(self._connections)
            self._connections.clear()
        for conn in connections:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        self._keepalive = None
        self._local = threading.local()


__all__ = ["SQLiteConnectionManager"]
