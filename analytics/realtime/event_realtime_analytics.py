"""
analytics/realtime/event_realtime_analytics.py
----------------------------------------------
The concrete Realtime implementation: a live, continuously-updated view of the
platform analytics, maintained by subscribing to an ``EventBus`` and exposed as
immutable snapshots.

``EventRealtimeAnalytics`` implements the ``RealtimeAnalytics`` port. Its guiding
principle is **reuse, not duplication**: it does not re-derive conversion, zone,
or dwell-time formulas. Instead it keeps the observed events in a thread-safe
in-memory view (``_FrozenEventView``, an ``EventRepository``) and, when a
snapshot is requested, runs the *already-delivered* analytics readers
(``EventConversionAnalytics``, ``EventZoneAnalytics``, ``EventDwellTimeAnalytics``)
over a consistent copy of that view. A live conversion rate is therefore the
exact same ``ConversionReport`` a batch computation would produce (STORAGE
§24.9 "read-model / projection hooks").

Dependencies (and only these): the ``EventBus`` abstraction (to subscribe), the
``EventRepository`` abstraction (optional, for replay bootstrap and reused by the
readers), the existing analytics readers, and the domain event vocabulary. It
never imports SQLite, SQL, a driver, the ``StorageFactory`` internals, or the
``PersistenceBridge`` internals — so it works unchanged against any backend and
attaches to the Event System purely as an ordinary subscriber.

Concurrency model (§19-style):

* Ingestion (the bus callback) takes a single lock, appends the event, and bumps
  O(1) counters — no per-event recomputation, no report allocation.
* ``snapshot`` copies the observed events under that same lock (a short critical
  section), releases it, and computes the reports outside the lock, so
  concurrent publishers are never blocked by a snapshot's aggregation work.
* Event arrival order is preserved by the append-ordered list; the readers are
  order-insensitive aggregations, and the view still exposes deterministic
  ``(timestamp, event_id)`` ordering to honour the repository contract.
"""

from __future__ import annotations

import threading
import time
from collections import Counter, deque
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import datetime, timezone
from types import TracebackType
from typing import Callable, Optional
from uuid import UUID

from analytics.conversion.event_conversion_analytics import (
    EventConversionAnalytics,
)
from analytics.dwell_time.event_dwell_time_analytics import (
    EventDwellTimeAnalytics,
)
from analytics.ports.errors import DataAccessError
from analytics.ports.realtime import RealtimeAnalytics, RealtimeSnapshot
from analytics.ports.window import AnalyticsWindow
from analytics.zone.event_zone_analytics import EventZoneAnalytics
from event import Event
from event_bus import EventBus
from event_types import EventType
from storage.ports.errors import StorageError, WriteError
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import EventQuery, Page, SortOrder


#: Default retention cap for the live event view. The engine keeps at most this
#: many most-recent events in memory (a ring buffer / sliding retention window),
#: so an unbounded stream can never exhaust memory. Large enough that ordinary
#: deployments never notice the bound, small enough to cap worst-case footprint.
DEFAULT_MAX_EVENTS: int = 100_000


def default_realtime_event_types() -> tuple[type[Event], ...]:
    """
    Return the platform's known concrete CV event types for subscription.

    ``LocalEventBus`` dispatches by *exact* concrete type, so the engine must
    subscribe to each concrete class rather than to the base ``Event``. The
    concrete classes are imported lazily (never at import time of this module):
    if ``event_types`` is unavailable an empty tuple is returned and the caller
    must supply ``event_types`` explicitly. Adding a new event type = adding it
    here (an extension point), not editing the engine logic. This mirrors the
    Storage bridge's registry without importing it (no bridge coupling).
    """
    try:
        from event_types import EntryEvent, ExitEvent, PurchaseEvent
    except Exception:  # noqa: BLE001 - degrade gracefully; caller may pass types
        return ()
    return (EntryEvent, ExitEvent, PurchaseEvent)


class _FrozenEventView(EventRepository):
    """
    Read-only, in-memory ``EventRepository`` over a fixed tuple of events.

    This is the seam that lets the realtime engine *reuse* the batch analytics
    readers: those readers require an ``EventRepository``, so a snapshot builds
    one of these over a consistent copy of the live events and hands it to them.
    It is a private, internal projection — never a durable backend — so it holds
    no connection, touches no disk, and imports no driver or SQL.

    It faithfully implements the read side of the ``EventQuery`` contract (the
    same filter/sort semantics the SQLite adapter implements in SQL) so the
    readers behave identically to how they would over a real backend. Writes are
    rejected: the view is immutable by construction.

    Args:
        events: The events to expose (already a private copy; not retained by
            the caller).
        type_counts: Optional precomputed ``event_type -> count`` map enabling an
            O(1) ``count`` for type-only queries (the conversion reader's access
            pattern). Falls back to a scan when unavailable or inapplicable.
    """

    __slots__ = ("_events", "_type_counts")

    def __init__(
        self,
        events: tuple[Event, ...],
        type_counts: Optional[Mapping[str, int]] = None,
    ) -> None:
        self._events = events
        self._type_counts = dict(type_counts) if type_counts is not None else None

    # ── Filtering / ordering (mirrors EventQuery semantics) ────────────────
    @staticmethod
    def _matches(event: Event, q: EventQuery) -> bool:
        if q.event_types and event.event_type not in q.event_types:
            return False
        if q.sources and event.source not in q.sources:
            return False
        if q.time_from is not None and event.timestamp < q.time_from:
            return False
        if q.time_to is not None and event.timestamp >= q.time_to:
            return False
        if q.correlation_id is not None:
            if event.metadata.get("correlation_id") != q.correlation_id:
                return False
        return True

    def _selected(self, q: EventQuery) -> list[Event]:
        matched = [e for e in self._events if self._matches(e, q)]
        matched.sort(
            key=lambda e: (e.timestamp, str(e.event_id)),
            reverse=q.sort is SortOrder.DESCENDING,
        )
        start = q.offset
        end = None if q.limit is None else q.offset + q.limit
        return matched[start:end]

    @staticmethod
    def _is_type_only(q: EventQuery) -> bool:
        return (
            bool(q.event_types)
            and not q.sources
            and q.time_from is None
            and q.time_to is None
            and q.correlation_id is None
            and q.offset == 0
            and q.limit is None
        )

    # ── Reads ──────────────────────────────────────────────────────────────
    def count(self, query: EventQuery) -> int:
        if self._type_counts is not None and self._is_type_only(query):
            return sum(self._type_counts.get(t, 0) for t in query.event_types)
        return sum(1 for e in self._events if self._matches(e, query))

    def stream(self, query: EventQuery) -> Iterator[Event]:
        yield from self._selected(query)

    def query(self, query: EventQuery) -> Page[Event]:
        total = sum(1 for e in self._events if self._matches(e, query))
        return Page(
            items=self._selected(query),
            total=total,
            limit=query.limit,
            offset=query.offset,
        )

    def get(self, event_id: UUID) -> Optional[Event]:
        return next(
            (e for e in self._events if e.event_id == event_id), None
        )

    def exists(self, event_id: UUID) -> bool:
        return any(e.event_id == event_id for e in self._events)

    def replay(
        self,
        query: EventQuery,
        bus: EventBus,
        rate: Optional[float] = None,
    ) -> int:
        if rate is not None and rate <= 0:
            raise ValueError("rate must be positive or None")
        ascending = EventQuery(
            event_types=query.event_types,
            sources=query.sources,
            time_from=query.time_from,
            time_to=query.time_to,
            correlation_id=query.correlation_id,
            limit=query.limit,
            offset=query.offset,
            sort=SortOrder.ASCENDING,
        )
        replayed = 0
        interval = (1.0 / rate) if rate is not None else 0.0
        for event in self._selected(ascending):
            bus.publish(event)
            replayed += 1
            if interval:
                time.sleep(interval)
        return replayed

    # ── Writes (rejected: the view is immutable) ───────────────────────────
    def save(self, event: Event) -> UUID:
        raise WriteError("realtime event view is read-only")

    def save_many(self, events: Iterable[Event]) -> int:
        raise WriteError("realtime event view is read-only")

    # ── Lifecycle (no external resource) ───────────────────────────────────
    def health_check(self) -> HealthStatus:
        return HealthStatus.HEALTHY

    def close(self) -> None:
        return None


class EventRealtimeAnalytics(RealtimeAnalytics):
    """
    Realtime analytics engine backed by an ``EventBus`` (and optionally an
    ``EventRepository`` for replay bootstrap).

    Args:
        bus: The event bus to subscribe to (any ``EventBus`` implementation).
        repository: Optional historical source for :meth:`bootstrap` (any
            ``EventRepository`` implementation). The engine never owns its
            lifecycle and never closes it. When ``None``, :meth:`bootstrap`
            raises.
        event_types: Concrete ``Event`` subclasses to subscribe to. Defaults to
            :func:`default_realtime_event_types`. Must resolve to at least one
            type, otherwise the engine would silently observe nothing.
        entry_type: ``event_type`` value denoting a visitor entry (conversion).
        purchase_type: ``event_type`` value denoting a purchase (conversion /
            zone).
        exit_type: ``event_type`` value denoting an exit (conversion).
        zone_key: ``payload`` key holding an event's zone identity (zone).
        visitor_key: ``payload`` key holding an event's visitor identity (zone).
        dwell_key: ``payload`` key holding an event's dwell-time value (dwell).
        clock: Monotonic seconds source used for the throughput denominator.
            Injectable for deterministic testing; defaults to
            :func:`time.monotonic`.
        max_events: Bound on how many most-recent events the live view retains
            (a ring buffer). Once reached, each new event evicts the oldest, so
            memory stays bounded no matter how long the stream runs. Snapshots
            are computed over the retained window; the lifetime
            ``processed_events`` counter is unaffected by eviction. Defaults to
            :data:`DEFAULT_MAX_EVENTS`. Pass ``None`` for an unbounded view
            (not recommended in production).

    Raises:
        ValueError: No event types resolved, a configured event-type value /
            payload key is empty, or ``max_events`` is not positive.
    """

    def __init__(
        self,
        bus: EventBus,
        *,
        repository: Optional[EventRepository] = None,
        event_types: Optional[Sequence[type[Event]]] = None,
        entry_type: str = EventType.ENTRY,
        purchase_type: str = EventType.PURCHASE,
        exit_type: str = EventType.EXIT,
        zone_key: str = "zone",
        visitor_key: str = "track_id",
        dwell_key: str = "cashier_seconds",
        clock: Callable[[], float] = time.monotonic,
        max_events: Optional[int] = DEFAULT_MAX_EVENTS,
    ) -> None:
        resolved_types = (
            tuple(event_types)
            if event_types is not None
            else default_realtime_event_types()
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

        self._entry_type = str(entry_type)
        self._purchase_type = str(purchase_type)
        self._exit_type = str(exit_type)
        self._zone_key = str(zone_key)
        self._visitor_key = str(visitor_key)
        self._dwell_key = str(dwell_key)
        for name, value in (
            ("entry_type", self._entry_type),
            ("purchase_type", self._purchase_type),
            ("exit_type", self._exit_type),
            ("zone_key", self._zone_key),
            ("visitor_key", self._visitor_key),
            ("dwell_key", self._dwell_key),
        ):
            if not value:
                raise ValueError(f"{name} must be a non-empty value")

        if max_events is not None and max_events <= 0:
            raise ValueError("max_events must be positive or None")

        self._bus = bus
        self._repository = repository
        self._event_types: tuple[type[Event], ...] = resolved_types
        self._clock = clock
        self._max_events = max_events

        # Live state, guarded by ``_lock``. An ``RLock`` keeps ingest/reset
        # composable if they ever call one another. ``_events`` is a bounded
        # ring buffer (``maxlen=max_events``): once full, appending evicts the
        # oldest event so memory cannot grow without limit.
        self._lock = threading.RLock()
        self._events: deque[Event] = deque(maxlen=max_events)
        self._type_counts: Counter[str] = Counter()
        self._processed = 0
        self._last_event_timestamp: Optional[datetime] = None
        self._start_time = self._clock()

        # Lifecycle, guarded by its own lock so start/close never race the
        # bus subscription set.
        self._lifecycle_lock = threading.Lock()
        self._started = False
        self._closed = False

    # ── Introspection ─────────────────────────────────────────────────────
    @property
    def event_types(self) -> tuple[type[Event], ...]:
        """The concrete event types this engine subscribes to."""
        return self._event_types

    @property
    def is_running(self) -> bool:
        """Whether the engine is started and not yet closed."""
        return self._started and not self._closed

    @property
    def processed_events(self) -> int:
        """Total events ingested since construction or the last :meth:`reset`."""
        with self._lock:
            return self._processed

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def start(self) -> "EventRealtimeAnalytics":
        with self._lifecycle_lock:
            if self._closed:
                raise RuntimeError("engine is closed and cannot be restarted")
            if self._started:
                return self
            for event_type in self._event_types:
                self._bus.subscribe(event_type, self._on_event)
            self._started = True
            return self

    def close(self) -> None:
        with self._lifecycle_lock:
            if self._closed:
                return
            if self._started:
                for event_type in self._event_types:
                    self._bus.unsubscribe(event_type, self._on_event)
            self._closed = True

    def __enter__(self) -> "EventRealtimeAnalytics":
        return self.start()

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    # ── Ingestion ──────────────────────────────────────────────────────────
    def _on_event(self, event: Event) -> None:
        """Bus subscriber: record one event into the live state (O(1))."""
        self._ingest(event)

    def _ingest(self, event: Event) -> None:
        with self._lock:
            events = self._events
            # When the ring buffer is full, the append below evicts the oldest
            # event. Decrement its type count first so ``_type_counts`` stays an
            # exact tally of the *retained* events (it backs the O(1) type-only
            # count the conversion reader relies on).
            if events.maxlen is not None and len(events) == events.maxlen:
                evicted_key = str(events[0].event_type)
                remaining = self._type_counts[evicted_key] - 1
                if remaining > 0:
                    self._type_counts[evicted_key] = remaining
                else:
                    del self._type_counts[evicted_key]
            events.append(event)
            self._type_counts[str(event.event_type)] += 1
            self._processed += 1
            self._last_event_timestamp = event.timestamp

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._type_counts.clear()
            self._processed = 0
            self._last_event_timestamp = None
            self._start_time = self._clock()

    # ── Replay bootstrap ───────────────────────────────────────────────────
    def bootstrap(self, window: AnalyticsWindow | None = None) -> int:
        if self._repository is None:
            raise RuntimeError(
                "no repository configured: cannot bootstrap from history"
            )
        window = window if window is not None else AnalyticsWindow()
        query = EventQuery(
            sources=window.sources,
            time_from=window.time_from,
            time_to=window.time_to,
        )
        ingested = 0
        try:
            for event in self._repository.stream(query):
                self._ingest(event)
                ingested += 1
        except StorageError as exc:
            raise DataAccessError(
                f"failed to stream events for realtime bootstrap: {exc}"
            ) from exc
        return ingested

    # ── Snapshot ────────────────────────────────────────────────────────────
    def snapshot(
        self, window: AnalyticsWindow | None = None
    ) -> RealtimeSnapshot:
        window = window if window is not None else AnalyticsWindow()

        # Short critical section: copy the live state, then compute outside the
        # lock so concurrent publishers are never blocked by aggregation work.
        with self._lock:
            events = tuple(self._events)
            type_counts = dict(self._type_counts)
            processed = self._processed
            last_ts = self._last_event_timestamp
            uptime = max(self._clock() - self._start_time, 0.0)

        throughput = (processed / uptime) if uptime > 0.0 else 0.0
        view = _FrozenEventView(events, type_counts)

        conversion = EventConversionAnalytics(
            view,
            entry_type=self._entry_type,
            purchase_type=self._purchase_type,
            exit_type=self._exit_type,
        ).conversion_rate(window)
        zones = EventZoneAnalytics(
            view,
            zone_key=self._zone_key,
            visitor_key=self._visitor_key,
            purchase_type=self._purchase_type,
        ).zone_report(window)
        dwell = EventDwellTimeAnalytics(
            view, dwell_key=self._dwell_key
        ).dwell_time(window)

        return RealtimeSnapshot(
            captured_at=datetime.now(timezone.utc),
            window=window,
            processed_events=processed,
            considered_events=zones.considered_events,
            last_event_timestamp=last_ts,
            uptime_seconds=uptime,
            events_per_second=throughput,
            conversion=conversion,
            zones=zones,
            dwell=dwell,
        )


__all__ = [
    "DEFAULT_MAX_EVENTS",
    "EventRealtimeAnalytics",
    "default_realtime_event_types",
]
