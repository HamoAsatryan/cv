"""
storage/bridge/persistence_bridge.py
-------------------------------------
The integration adapter that attaches the Storage System to the Event System
(STORAGE_SYSTEM_DESIGN.md §4.4, §12, §14, §16, §19, §22).

``PersistenceBridge`` is the **only** point of contact between the two systems.
It subscribes to an ``EventBus`` as an ordinary subscriber and forwards every
received ``Event`` to an ``EventRepository``, so every published event is
persisted automatically without the producers (or the bus) knowing that storage
exists. The bus and the event definitions are never modified (§22).

Design properties honoured:

* **Dependency Inversion / backend neutrality** — the bridge depends only on the
  ``EventBus`` and ``EventRepository`` *abstractions* (plus the domain ``Event``
  and the domain-typed ``StorageError`` hierarchy). It never imports SQLite, a
  driver, or a concrete repository, so it works with *any* backend unchanged.
* **Ordering preserved** — events are forwarded in arrival order. In batched
  mode a single writer thread drains a FIFO queue, so the repository sees them
  in order and assigns its monotonic ``sequence`` accordingly (§12, §14).
* **Never blocks the bus unnecessarily** — in the default *batched* mode the bus
  callback only enqueues (O(1)); a dedicated writer thread performs disk I/O, so
  producers never block on persistence (§19). Backpressure (a bounded, blocking
  queue) is applied only under sustained overload, never in steady state.
* **Failure isolation** — a persistence failure can never break the CV pipeline.
  Every repository error is caught and logged (mirroring ``LocalEventBus``,
  which already isolates subscriber exceptions), so the MVP keeps running even
  if storage is down (§16).
* **No lost events** — on close the queue is drained and flushed before the
  writer thread stops (forced flush, §14/§17); a whole-batch write failure falls
  back to isolated per-event writes so one bad event never discards its
  batch-mates.
* **Concurrency-safe** — the queue is the synchronization point; lifecycle
  transitions are guarded by a lock; counters are guarded by their own lock.
* **Clean lifecycle** — explicit ``start`` / ``close`` (and the context-manager
  protocol) make composition-root wiring deterministic. The bridge never closes
  the repository it was given — it does not own that resource.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from types import TracebackType
from typing import Final, Optional, Union

from event import Event
from event_bus import EventBus

from storage.ports.errors import StorageError
from storage.ports.event_repository import EventRepository

logger = logging.getLogger(__name__)


class BridgeMode(Enum):
    """
    How the bridge writes forwarded events to the repository (§12).

    * ``IMMEDIATE`` — persist synchronously inside the bus callback (one
      ``save`` per event). Simplest and lowest-latency-to-durability; the bus
      thread is briefly occupied by the write.
    * ``BATCHED`` — enqueue in the bus callback and let a dedicated writer
      thread flush accumulated events with ``save_many`` on a size/time trigger
      (§14). The default: it keeps the bus non-blocking and amortizes
      transaction cost under high event rates.
    """

    IMMEDIATE = "immediate"
    BATCHED = "batched"


@dataclass(frozen=True, slots=True)
class BridgeStats:
    """
    A point-in-time snapshot of the bridge's counters.

    Attributes:
        received: Events handed to the bridge by the bus (subscriber invoked).
        persisted: Events durably written to the repository (a write that did
            not raise). Idempotent no-ops for already-stored ids still count as
            persisted, because the event is present in storage.
        failed: Events that could not be persisted after the isolated-retry
            fallback and were logged (and routed to ``on_error`` if provided).
    """

    received: int
    persisted: int
    failed: int


class _Shutdown:
    """Sentinel type enqueued to tell the writer thread to drain and stop."""


_SHUTDOWN: Final = _Shutdown()

_QueueItem = Union[Event, _Shutdown]

#: Callback invoked when an event ultimately fails to persist (§16). Receives
#: the offending event and the domain-typed error.
OnErrorCallback = Callable[[Event, StorageError], None]


def default_bridge_event_types() -> tuple[type[Event], ...]:
    """
    Return the platform's known concrete CV event types for subscription (§22).

    ``LocalEventBus`` dispatches by *exact* concrete type, so the bridge must
    subscribe to each concrete class rather than to the base ``Event``. The
    concrete classes are imported lazily (never at import time of this module),
    mirroring the serializer's registry: if ``event_types`` is unavailable an
    empty tuple is returned and the caller must supply ``event_types``
    explicitly. Adding a new event type = adding it here (an extension point),
    not editing the bridge logic.
    """
    try:
        from event_types import EntryEvent, ExitEvent, PurchaseEvent
    except Exception:  # noqa: BLE001 - degrade gracefully; caller may pass types
        return ()
    return (EntryEvent, ExitEvent, PurchaseEvent)


class PersistenceBridge:
    """
    Subscribes to an ``EventBus`` and persists every received event.

    Args:
        bus: The event bus to subscribe to (any ``EventBus`` implementation).
        repository: The repository events are written to (any ``EventRepository``
            implementation). The bridge does not own its lifecycle and never
            closes it.
        event_types: Concrete ``Event`` subclasses to subscribe to. Defaults to
            :func:`default_bridge_event_types`. Must resolve to at least one
            type, otherwise the bridge would silently persist nothing.
        mode: :class:`BridgeMode` — ``BATCHED`` (default) or ``IMMEDIATE``.
        batch_size: Max events per flush in batched mode (size trigger, §14).
        flush_interval_s: Max seconds a buffered event waits before a flush
            (time trigger, §14); also bounds shutdown latency.
        queue_maxsize: Upper bound on buffered events in batched mode. When full,
            the bus callback blocks (backpressure) instead of growing memory
            without bound (§14). ``0`` means unbounded.
        on_error: Optional callback invoked with ``(event, error)`` when an event
            ultimately fails to persist. Exceptions it raises are swallowed and
            logged so a faulty callback cannot break the pipeline.

    Raises:
        ValueError: No event types resolved, or a numeric argument is invalid.
    """

    def __init__(
        self,
        bus: EventBus,
        repository: EventRepository,
        *,
        event_types: Optional[Sequence[type[Event]]] = None,
        mode: BridgeMode = BridgeMode.BATCHED,
        batch_size: int = 100,
        flush_interval_s: float = 0.5,
        queue_maxsize: int = 10_000,
        on_error: Optional[OnErrorCallback] = None,
    ) -> None:
        resolved_types = (
            tuple(event_types)
            if event_types is not None
            else default_bridge_event_types()
        )
        if not resolved_types:
            raise ValueError(
                "no event types to subscribe to: pass event_types explicitly "
                "(the concrete CV event types could not be imported)"
            )
        if not all(
            isinstance(t, type) and issubclass(t, Event) for t in resolved_types
        ):
            raise TypeError("event_types must all be Event subclasses")
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        if flush_interval_s <= 0:
            raise ValueError("flush_interval_s must be positive")
        if queue_maxsize < 0:
            raise ValueError("queue_maxsize must be non-negative")

        self._bus = bus
        self._repository = repository
        self._event_types: tuple[type[Event], ...] = resolved_types
        self._mode = mode
        self._batch_size = int(batch_size)
        self._flush_interval_s = float(flush_interval_s)
        self._on_error = on_error

        self._queue: queue.Queue[_QueueItem] = queue.Queue(maxsize=queue_maxsize)
        self._thread: Optional[threading.Thread] = None

        self._lifecycle_lock = threading.Lock()
        self._started = False
        self._closed = False

        self._stats_lock = threading.Lock()
        self._received = 0
        self._persisted = 0
        self._failed = 0

    # ── Introspection ─────────────────────────────────────────────────────
    @property
    def mode(self) -> BridgeMode:
        """The write mode this bridge operates in."""
        return self._mode

    @property
    def event_types(self) -> tuple[type[Event], ...]:
        """The concrete event types this bridge subscribes to."""
        return self._event_types

    @property
    def is_running(self) -> bool:
        """Whether the bridge is started and not yet closed."""
        return self._started and not self._closed

    def stats(self) -> BridgeStats:
        """Return a consistent snapshot of the bridge's counters."""
        with self._stats_lock:
            return BridgeStats(
                received=self._received,
                persisted=self._persisted,
                failed=self._failed,
            )

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def start(self) -> "PersistenceBridge":
        """
        Subscribe to the bus and, in batched mode, start the writer thread.

        Idempotent: a second call while already running is a no-op. Returns
        ``self`` so it can be used inline.

        Raises:
            RuntimeError: The bridge has already been closed.
        """
        with self._lifecycle_lock:
            if self._closed:
                raise RuntimeError("bridge is closed and cannot be restarted")
            if self._started:
                return self
            if self._mode is BridgeMode.BATCHED:
                self._thread = threading.Thread(
                    target=self._run,
                    name="persistence-bridge-writer",
                    daemon=True,
                )
                self._thread.start()
            # Subscribe last so a running writer already exists for any event
            # dispatched the instant we attach.
            for event_type in self._event_types:
                self._bus.subscribe(event_type, self._handle)
            self._started = True
            return self

    def close(self) -> None:
        """
        Unsubscribe from the bus, flush all buffered events, and stop.

        Idempotent and safe to call more than once. In batched mode this drains
        the queue and joins the writer thread so no successfully published event
        is lost (forced flush, §14/§17). The injected repository is *not* closed
        — the bridge does not own it.
        """
        with self._lifecycle_lock:
            if self._closed:
                return
            was_started = self._started
            if was_started:
                for event_type in self._event_types:
                    self._bus.unsubscribe(event_type, self._handle)
            self._closed = True

        if not was_started or self._mode is not BridgeMode.BATCHED:
            return

        # Signal the writer to drain remaining events, then flush, then stop.
        self._queue.put(_SHUTDOWN)
        if self._thread is not None:
            self._thread.join()
            self._thread = None
        # Belt-and-braces: persist any straggler enqueued during the close race.
        self._drain_leftovers()

    def flush(self) -> None:
        """
        Block until every currently-buffered event has been processed.

        A no-op in immediate mode (writes are already synchronous). In batched
        mode it waits for the writer to drain the queue up to this point; it does
        not stop the bridge.
        """
        if self._mode is BridgeMode.BATCHED:
            self._queue.join()

    def __enter__(self) -> "PersistenceBridge":
        return self.start()

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    # ── Bus callback ──────────────────────────────────────────────────────
    def _handle(self, event: Event) -> None:
        """Bus subscriber: forward one event for persistence (never raises)."""
        self._bump_received()
        if self._mode is BridgeMode.IMMEDIATE:
            self._persist_one(event)
            return
        # Batched: enqueue for the writer thread. If we are already closing, the
        # writer may be gone — persist synchronously so the event is not lost.
        if self._closed:
            self._persist_one(event)
            return
        # Blocks only when the bounded queue is full (backpressure), never in
        # steady state; keeps memory bounded without dropping events (§14).
        self._queue.put(event)

    # ── Writer thread (batched mode) ──────────────────────────────────────
    def _run(self) -> None:
        stop = False
        while not stop:
            batch, gets, stop = self._collect_batch()
            try:
                if batch:
                    self._persist_batch(batch)
            finally:
                for _ in range(gets):
                    self._queue.task_done()

    def _collect_batch(self) -> tuple[list[Event], int, bool]:
        """
        Gather up to ``batch_size`` events, bounded by ``flush_interval_s``.

        Returns the collected events, the number of raw queue reads performed
        (so the caller can balance ``task_done``), and whether a shutdown
        sentinel was seen.
        """
        batch: list[Event] = []
        gets = 0
        try:
            item = self._queue.get(timeout=self._flush_interval_s)
        except queue.Empty:
            return batch, gets, False
        gets += 1
        if isinstance(item, _Shutdown):
            return batch, gets, True
        batch.append(item)

        deadline = time.monotonic() + self._flush_interval_s
        while len(batch) < self._batch_size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                item = self._queue.get(timeout=remaining)
            except queue.Empty:
                break
            gets += 1
            if isinstance(item, _Shutdown):
                return batch, gets, True
            batch.append(item)
        return batch, gets, False

    def _drain_leftovers(self) -> None:
        """Persist anything left in the queue after the writer thread stops."""
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return
            try:
                if not isinstance(item, _Shutdown):
                    self._persist_one(item)
            finally:
                self._queue.task_done()

    # ── Persistence (failure-isolated) ────────────────────────────────────
    def _persist_batch(self, batch: list[Event]) -> None:
        """
        Write a batch atomically; on failure, retry each event in isolation.

        A whole-batch failure (e.g. one malformed event aborting the
        transaction) must not discard the batch's healthy events, so we fall
        back to per-event writes. No exception escapes — the pipeline is never
        broken by storage (§16).
        """
        try:
            self._repository.save_many(batch)
        except StorageError as exc:
            logger.warning(
                "batch persist of %d event(s) failed (%s); "
                "retrying events individually",
                len(batch),
                exc,
            )
            for event in batch:
                self._persist_one(event)
            return
        except Exception:  # noqa: BLE001 - defensive: writer thread must survive
            logger.exception(
                "unexpected error persisting batch of %d event(s); "
                "retrying events individually",
                len(batch),
            )
            for event in batch:
                self._persist_one(event)
            return
        self._bump_persisted(len(batch))

    def _persist_one(self, event: Event) -> None:
        """Write a single event, catching and reporting any failure (§16)."""
        try:
            self._repository.save(event)
        except StorageError as exc:
            self._bump_failed()
            logger.error(
                "failed to persist event %s (type=%s): %s",
                event.event_id,
                event.event_type,
                exc,
            )
            self._notify_error(event, exc)
        except Exception as exc:  # noqa: BLE001 - never break the pipeline (§16)
            self._bump_failed()
            logger.exception(
                "unexpected error persisting event %s (type=%s)",
                event.event_id,
                event.event_type,
            )
            self._notify_error(event, StorageError(str(exc)))
        else:
            self._bump_persisted(1)

    def _notify_error(self, event: Event, error: StorageError) -> None:
        if self._on_error is None:
            return
        try:
            self._on_error(event, error)
        except Exception:  # noqa: BLE001 - a faulty callback must not propagate
            logger.exception("on_error callback raised for event %s", event.event_id)

    # ── Counters ──────────────────────────────────────────────────────────
    def _bump_received(self) -> None:
        with self._stats_lock:
            self._received += 1

    def _bump_persisted(self, n: int) -> None:
        with self._stats_lock:
            self._persisted += n

    def _bump_failed(self) -> None:
        with self._stats_lock:
            self._failed += 1


__all__ = [
    "PersistenceBridge",
    "BridgeMode",
    "BridgeStats",
    "OnErrorCallback",
    "default_bridge_event_types",
]
