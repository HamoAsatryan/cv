"""
storage/ports/event_repository.py
---------------------------------
The storage abstraction / port (STORAGE_SYSTEM_DESIGN.md §4.1, §5).

``EventRepository`` is the single seam through which the platform persists and
retrieves events. It speaks only in domain terms — ``Event``, ``EventQuery``,
``Page`` — and deliberately exposes no backend concerns (no cursors,
connections, SQL, or driver types appear in any signature). This is what makes
SQLite → PostgreSQL / ClickHouse / Redis / Kafka a drop-in swap.

This module defines the *contract only*. It contains no concrete backend
implementation. Every adapter (SQLite first) must satisfy the behavioral
contract documented on each method, and every adapter must pass the shared
contract test suite unchanged (Liskov Substitution, §23).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from enum import Enum
from types import TracebackType
from typing import Optional
from uuid import UUID

from event import Event
from event_bus import EventBus

from storage.ports.query import EventQuery, Page


class HealthStatus(Enum):
    """Result of a repository liveness / connectivity probe (``health_check``)."""

    HEALTHY = "healthy"
    UNAVAILABLE = "unavailable"


class EventRepository(ABC):
    """
    Abstract, backend-neutral repository for persisting and retrieving events.

    Behavioral contract (must hold for every implementation):

    * **Idempotent writes** — persistence is keyed on ``Event.event_id``.
      Re-delivering the same event never creates a duplicate.
    * **Atomic batches** — ``save_many`` is all-or-nothing per transaction.
    * **Backend neutrality** — inputs and outputs are domain objects only.
    * **Deterministic ordering** — reads and replay are ordered by
      ``(timestamp, event_id)`` per the query's ``SortOrder``.
    * **Thread safety** — implementations must be safe to call from multiple
      threads (§19).
    * **Domain-typed failures** — errors are raised from ``storage.ports.errors``
      (``StorageError`` and subclasses), never as raw driver exceptions (§16).
    * **Lifecycle** — supports the context-manager protocol (open → use →
      ``close``) for deterministic wiring at the composition root.
    """

    # ── Writes ────────────────────────────────────────────────────────────
    @abstractmethod
    def save(self, event: Event) -> UUID:
        """
        Persist a single event and return its ``event_id``.

        Idempotent: saving an event whose ``event_id`` already exists is a
        no-op and still returns that id. One ``save`` is one implicit
        transaction.

        Raises:
            WriteError: The write failed.
            StorageError: Any other storage-level failure.
        """
        raise NotImplementedError

    @abstractmethod
    def save_many(self, events: Iterable[Event]) -> int:
        """
        Persist a batch of events atomically and return the number written.

        The batch is committed in a single transaction (all-or-nothing).
        Duplicate ``event_id`` values within the batch, or already-persisted
        ids, are tolerated idempotently and are not counted as new writes.

        Raises:
            WriteError: The batch failed and was rolled back.
            StorageError: Any other storage-level failure.
        """
        raise NotImplementedError

    # ── Point reads ───────────────────────────────────────────────────────
    @abstractmethod
    def get(self, event_id: UUID) -> Optional[Event]:
        """
        Return the event with ``event_id``, or ``None`` if it does not exist.

        Reconstructs the correct concrete ``Event`` subclass.

        Raises:
            ReadError: The lookup failed.
        """
        raise NotImplementedError

    @abstractmethod
    def exists(self, event_id: UUID) -> bool:
        """
        Return whether an event with ``event_id`` is persisted.

        A cheap idempotency probe that avoids materializing the event.

        Raises:
            ReadError: The probe failed.
        """
        raise NotImplementedError

    # ── Filtered reads ────────────────────────────────────────────────────
    @abstractmethod
    def query(self, query: EventQuery) -> Page[Event]:
        """
        Return a filtered, ordered, paginated page of events.

        Raises:
            ReadError: The query failed.
        """
        raise NotImplementedError

    @abstractmethod
    def stream(self, query: EventQuery) -> Iterator[Event]:
        """
        Lazily yield matching events in query order.

        Bounded-memory scan intended for replay and export: implementations
        must not load the full result set into memory.

        Raises:
            ReadError: The scan failed.
        """
        raise NotImplementedError

    @abstractmethod
    def count(self, query: EventQuery) -> int:
        """
        Return the number of events matching ``query`` (ignoring limit/offset).

        Raises:
            ReadError: The count failed.
        """
        raise NotImplementedError

    # ── Replay ────────────────────────────────────────────────────────────
    @abstractmethod
    def replay(
        self,
        query: EventQuery,
        bus: EventBus,
        rate: Optional[float] = None,
    ) -> int:
        """
        Re-publish persisted events onto ``bus`` and return the number replayed.

        Events are streamed and re-published in ``(timestamp, event_id)``
        ascending order, preserving original causal order regardless of how
        they were written. Replay is read-only against storage; it never
        mutates stored rows. Replayed events keep their original ``event_id``,
        so idempotent consumers do not duplicate work.

        Args:
            query: Selects which persisted events to replay.
            bus: Target event bus to publish onto.
            rate: Optional pacing in events per second. ``None`` replays as
                fast as possible; a positive value throttles to simulate
                wall-clock playback.

        Raises:
            ReadError: Reading persisted events failed.
            StorageError: Any other storage-level failure.
        """
        raise NotImplementedError

    # ── Lifecycle ─────────────────────────────────────────────────────────
    @abstractmethod
    def health_check(self) -> HealthStatus:
        """
        Probe backend liveness / connectivity.

        Returns:
            ``HealthStatus.HEALTHY`` if the backend is reachable and usable,
            otherwise ``HealthStatus.UNAVAILABLE``.
        """
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        """
        Release resources and flush any pending writes.

        Must be safe to call more than once (idempotent).
        """
        raise NotImplementedError

    # Context-manager lifecycle (open → use → close). Concrete by default:
    # these delegate to ``close`` so every adapter gets deterministic teardown
    # without re-implementing the protocol.
    def __enter__(self) -> "EventRepository":
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()


__all__ = ["EventRepository", "HealthStatus"]
