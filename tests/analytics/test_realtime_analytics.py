"""
tests/analytics/test_realtime_analytics.py
------------------------------------------
Unit tests for the Analytics Engine's final milestone: realtime analytics
(PLATFORM_ARCHITECTURE §1.4 "Add real-time analytics capabilities").

Layered like the conversion / heatmap / dwell-time / zone suites:

* **Value object** — ``RealtimeSnapshot`` contract (defaults, immutability,
  validation, derived helpers) and its reuse of the existing report VOs.
* **Port structure** — ``RealtimeAnalytics`` is abstract with the declared
  method surface; incomplete subclasses cannot be instantiated.
* **Behavioral contract** — ``EventRealtimeAnalytics`` over a real
  ``LocalEventBus`` and a fake ``EventRepository``: live ingestion, immutable
  snapshots that reuse the conversion / zone / dwell calculations, ``reset``,
  replay ``bootstrap``, lifecycle (start/close/idempotency), window filtering,
  throughput / last-timestamp counters, thread safety under concurrent
  publishers, and storage-error translation.

The engine is exercised purely through the ``EventBus`` and ``EventRepository``
abstractions, proving it depends on no concrete backend (no SQLite, no SQL).
"""

from __future__ import annotations

import inspect
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

import pytest

from analytics import (
    AnalyticsWindow,
    ConversionReport,
    DataAccessError,
    DwellTimeReport,
    EventRealtimeAnalytics,
    RealtimeAnalytics,
    RealtimeSnapshot,
    ZoneReport,
    build_realtime_analytics,
)
from analytics.factory import AnalyticsEngine
from analytics.realtime.event_realtime_analytics import DEFAULT_MAX_EVENTS
from event import Event
from event_bus import EventBus
from local_event_bus import LocalEventBus
from storage.ports.errors import ReadError, StorageError, WriteError
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import EventQuery, Page

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


# ──────────────────────────────────────────────────────────────
# Test doubles / helpers
# ──────────────────────────────────────────────────────────────
class _FakeRepository(EventRepository):
    """In-memory repository applying ``EventQuery`` filters, for bootstrap."""

    def __init__(self) -> None:
        self._events: list[Event] = []
        self.stream_queries: list[EventQuery] = []
        self.fail: Optional[StorageError] = None

    def add(self, event: Event) -> "_FakeRepository":
        self._events.append(event)
        return self

    def _matches(self, event: Event, q: EventQuery) -> bool:
        if q.event_types and event.event_type not in q.event_types:
            return False
        if q.sources and event.source not in q.sources:
            return False
        if q.time_from is not None and event.timestamp < q.time_from:
            return False
        if q.time_to is not None and event.timestamp >= q.time_to:
            return False
        return True

    def stream(self, query: EventQuery):
        self.stream_queries.append(query)
        if self.fail is not None:
            raise self.fail
        yield from (e for e in self._events if self._matches(e, query))

    def save(self, event: Event) -> UUID:  # pragma: no cover - unused
        self._events.append(event)
        return event.event_id

    def save_many(self, events) -> int:  # pragma: no cover - unused
        materialized = list(events)
        self._events.extend(materialized)
        return len(materialized)

    def get(self, event_id: UUID) -> Optional[Event]:  # pragma: no cover
        return next((e for e in self._events if e.event_id == event_id), None)

    def exists(self, event_id: UUID) -> bool:  # pragma: no cover
        return any(e.event_id == event_id for e in self._events)

    def query(self, query: EventQuery) -> Page[Event]:  # pragma: no cover
        items = [e for e in self._events if self._matches(e, query)]
        return Page(items=items, total=len(items))

    def count(self, query: EventQuery) -> int:  # pragma: no cover
        return sum(1 for e in self._events if self._matches(e, query))

    def replay(self, query, bus: EventBus, rate=None) -> int:  # pragma: no cover
        return 0

    def health_check(self) -> HealthStatus:  # pragma: no cover
        return HealthStatus.HEALTHY

    def close(self) -> None:  # pragma: no cover
        return None


class _Clock:
    """A controllable monotonic clock for deterministic throughput tests."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def _event(
    *,
    event_type: str = "entry",
    source: str = "cam",
    zone: Any = None,
    visitor: Any = None,
    dwell: Any = None,
    timestamp: Optional[datetime] = None,
) -> Event:
    payload: dict[str, Any] = {}
    if zone is not None:
        payload["zone"] = zone
    if visitor is not None:
        payload["track_id"] = visitor
    if dwell is not None:
        payload["cashier_seconds"] = dwell
    kwargs: dict[str, Any] = {"payload": payload}
    if timestamp is not None:
        kwargs["timestamp"] = timestamp
    return Event(event_type=event_type, source=source, **kwargs)


@pytest.fixture
def bus() -> LocalEventBus:
    return LocalEventBus()


def _engine(bus: EventBus, **kwargs: Any) -> EventRealtimeAnalytics:
    """A started engine that subscribes to the base ``Event`` type."""
    kwargs.setdefault("event_types", (Event,))
    engine = EventRealtimeAnalytics(bus, **kwargs)
    return engine


# ──────────────────────────────────────────────────────────────
# RealtimeSnapshot value object
# ──────────────────────────────────────────────────────────────
class TestRealtimeSnapshot:
    def _snapshot(self, **overrides: Any) -> RealtimeSnapshot:
        window = overrides.pop("window", AnalyticsWindow())
        considered = overrides.pop("considered_events", 3)
        base: dict[str, Any] = dict(
            captured_at=BASE_TS,
            window=window,
            processed_events=3,
            considered_events=considered,
            last_event_timestamp=BASE_TS,
            uptime_seconds=1.5,
            events_per_second=2.0,
            conversion=ConversionReport(
                window=window,
                visitors=2,
                purchases=1,
                exits=0,
                conversion_rate=0.5,
            ),
            zones=ZoneReport(
                window=window,
                considered_events=considered,
                zoned_events=0,
                zones=(),
            ),
            dwell=DwellTimeReport(
                window=window,
                considered_events=considered,
                sample_count=0,
                total_seconds=0.0,
                average_seconds=0.0,
                median_seconds=0.0,
                minimum_seconds=0.0,
                maximum_seconds=0.0,
                percentiles=(),
                per_source=(),
            ),
        )
        base.update(overrides)
        return RealtimeSnapshot(**base)

    def test_holds_values(self):
        s = self._snapshot()
        assert s.processed_events == 3
        assert s.considered_events == 3
        assert s.events_per_second == 2.0

    def test_convenience_accessors(self):
        s = self._snapshot()
        assert s.visitor_count == 2
        assert s.purchase_count == 1
        assert s.exit_count == 0
        assert s.conversion_rate == pytest.approx(0.5)
        assert s.conversion_percentage == pytest.approx(50.0)
        assert s.zone_count == 0
        assert s.busiest_zone is None

    def test_is_empty(self):
        empty = self._snapshot(
            processed_events=0,
            considered_events=0,
            conversion=ConversionReport(
                window=AnalyticsWindow(),
                visitors=0,
                purchases=0,
                exits=0,
                conversion_rate=0.0,
            ),
            zones=ZoneReport(
                window=AnalyticsWindow(),
                considered_events=0,
                zoned_events=0,
                zones=(),
            ),
            dwell=DwellTimeReport(
                window=AnalyticsWindow(),
                considered_events=0,
                sample_count=0,
                total_seconds=0.0,
                average_seconds=0.0,
                median_seconds=0.0,
                minimum_seconds=0.0,
                maximum_seconds=0.0,
                percentiles=(),
                per_source=(),
            ),
        )
        assert empty.is_empty is True
        assert self._snapshot().is_empty is False

    def test_is_immutable(self):
        s = self._snapshot()
        with pytest.raises(Exception):
            s.processed_events = 9  # type: ignore[misc]

    def test_is_hashable(self):
        assert hash(self._snapshot()) is not None

    def test_rejects_negative_processed(self):
        with pytest.raises(ValueError):
            self._snapshot(processed_events=-1)

    def test_rejects_considered_exceeding_processed(self):
        with pytest.raises(ValueError):
            self._snapshot(processed_events=1, considered_events=2)

    def test_rejects_negative_throughput(self):
        with pytest.raises(ValueError):
            self._snapshot(events_per_second=-1.0)

    def test_rejects_non_finite_uptime(self):
        with pytest.raises(ValueError):
            self._snapshot(uptime_seconds=float("inf"))

    def test_rejects_window_mismatch(self):
        other = AnalyticsWindow(sources=("x",))
        with pytest.raises(ValueError):
            self._snapshot(
                conversion=ConversionReport(
                    window=other,
                    visitors=2,
                    purchases=1,
                    exits=0,
                    conversion_rate=0.5,
                )
            )

    def test_rejects_considered_disagreement(self):
        # zones report 3 considered but the snapshot claims 2 — inconsistent.
        window = AnalyticsWindow()
        with pytest.raises(ValueError):
            RealtimeSnapshot(
                captured_at=BASE_TS,
                window=window,
                processed_events=3,
                considered_events=2,
                last_event_timestamp=BASE_TS,
                uptime_seconds=1.0,
                events_per_second=1.0,
                conversion=ConversionReport(
                    window=window,
                    visitors=0,
                    purchases=0,
                    exits=0,
                    conversion_rate=0.0,
                ),
                zones=ZoneReport(
                    window=window,
                    considered_events=3,
                    zoned_events=0,
                    zones=(),
                ),
                dwell=DwellTimeReport(
                    window=window,
                    considered_events=2,
                    sample_count=0,
                    total_seconds=0.0,
                    average_seconds=0.0,
                    median_seconds=0.0,
                    minimum_seconds=0.0,
                    maximum_seconds=0.0,
                    percentiles=(),
                    per_source=(),
                ),
            )


# ──────────────────────────────────────────────────────────────
# Port structure
# ──────────────────────────────────────────────────────────────
class TestPortStructure:
    def test_port_is_abstract(self):
        with pytest.raises(TypeError):
            RealtimeAnalytics()  # type: ignore[abstract]

    def test_declares_method_surface(self):
        for name in ("start", "close", "snapshot", "reset", "bootstrap"):
            assert name in RealtimeAnalytics.__abstractmethods__

    def test_incomplete_subclass_cannot_instantiate(self):
        class Partial(RealtimeAnalytics):
            pass

        with pytest.raises(TypeError):
            Partial()  # type: ignore[abstract]

    def test_signature_defaults(self):
        sig = inspect.signature(RealtimeAnalytics.snapshot)
        assert sig.parameters["window"].default is None

    def test_implementation_is_a_realtime_analytics(self, bus):
        assert isinstance(_engine(bus), RealtimeAnalytics)


# ──────────────────────────────────────────────────────────────
# Lifecycle
# ──────────────────────────────────────────────────────────────
class TestLifecycle:
    def test_starts_and_subscribes(self, bus):
        engine = _engine(bus).start()
        assert engine.is_running is True
        assert bus.get_subscribers(Event)  # engine attached

    def test_start_is_idempotent(self, bus):
        engine = _engine(bus)
        engine.start()
        engine.start()
        assert len(bus.get_subscribers(Event)) == 1

    def test_close_unsubscribes(self, bus):
        engine = _engine(bus).start()
        engine.close()
        assert engine.is_running is False
        assert bus.get_subscribers(Event) == []

    def test_close_is_idempotent(self, bus):
        engine = _engine(bus).start()
        engine.close()
        engine.close()

    def test_cannot_restart_after_close(self, bus):
        engine = _engine(bus).start()
        engine.close()
        with pytest.raises(RuntimeError):
            engine.start()

    def test_context_manager(self, bus):
        with _engine(bus) as engine:
            assert engine.is_running is True
            bus.publish(_event(event_type="entry", visitor=1))
        assert engine.is_running is False
        # State remains readable after close.
        assert engine.snapshot().visitor_count == 1

    def test_events_before_start_are_ignored(self, bus):
        engine = _engine(bus)
        bus.publish(_event(event_type="entry", visitor=1))  # not subscribed yet
        engine.start()
        assert engine.snapshot().processed_events == 0

    def test_events_after_close_are_ignored(self, bus):
        engine = _engine(bus).start()
        engine.close()
        bus.publish(_event(event_type="entry", visitor=1))
        assert engine.snapshot().processed_events == 0


# ──────────────────────────────────────────────────────────────
# Live ingestion & snapshot metrics (reuse of batch calculations)
# ──────────────────────────────────────────────────────────────
class TestLiveMetrics:
    def test_live_conversion(self, bus):
        engine = _engine(bus).start()
        bus.publish(_event(event_type="entry", visitor=1))
        bus.publish(_event(event_type="entry", visitor=2))
        bus.publish(_event(event_type="purchase", visitor=1))
        snap = engine.snapshot()
        assert snap.visitor_count == 2
        assert snap.purchase_count == 1
        assert snap.conversion_rate == pytest.approx(0.5)
        assert snap.processed_events == 3

    def test_live_zone_counters(self, bus):
        engine = _engine(bus).start()
        bus.publish(_event(event_type="entry", zone="a", visitor=1))
        bus.publish(_event(event_type="entry", zone="a", visitor=2))
        bus.publish(_event(event_type="purchase", zone="cashier", visitor=1))
        snap = engine.snapshot()
        a = snap.zones.zone("a")
        assert a is not None
        assert a.event_count == 2
        assert a.visitor_count == 2
        assert snap.zone_count == 2

    def test_live_dwell_statistics(self, bus):
        engine = _engine(bus).start()
        bus.publish(_event(event_type="purchase", source="s", dwell=4.0))
        bus.publish(_event(event_type="purchase", source="s", dwell=6.0))
        snap = engine.snapshot()
        assert snap.dwell.sample_count == 2
        assert snap.dwell.average_seconds == pytest.approx(5.0)
        assert snap.dwell.maximum_seconds == pytest.approx(6.0)

    def test_last_event_timestamp(self, bus):
        engine = _engine(bus).start()
        bus.publish(_event(event_type="entry", timestamp=BASE_TS))
        later = BASE_TS + timedelta(minutes=5)
        bus.publish(_event(event_type="entry", timestamp=later))
        assert engine.snapshot().last_event_timestamp == later

    def test_empty_snapshot(self, bus):
        engine = _engine(bus).start()
        snap = engine.snapshot()
        assert snap.is_empty is True
        assert snap.visitor_count == 0
        assert snap.dwell.is_empty is True
        assert snap.zones.is_empty is True
        assert snap.last_event_timestamp is None

    def test_snapshot_is_immutable_point_in_time(self, bus):
        engine = _engine(bus).start()
        bus.publish(_event(event_type="entry", visitor=1))
        snap = engine.snapshot()
        bus.publish(_event(event_type="entry", visitor=2))
        # The earlier snapshot must not change after later events.
        assert snap.visitor_count == 1
        assert engine.snapshot().visitor_count == 2


# ──────────────────────────────────────────────────────────────
# Throughput
# ──────────────────────────────────────────────────────────────
class TestThroughput:
    def test_throughput_uses_clock(self, bus):
        clock = _Clock(0.0)
        engine = _engine(bus, clock=clock).start()
        for _ in range(4):
            bus.publish(_event(event_type="entry", visitor=1))
        clock.now = 2.0
        snap = engine.snapshot()
        assert snap.uptime_seconds == pytest.approx(2.0)
        assert snap.events_per_second == pytest.approx(2.0)

    def test_zero_uptime_is_zero_throughput(self, bus):
        clock = _Clock(5.0)
        engine = _engine(bus, clock=clock).start()
        bus.publish(_event(event_type="entry", visitor=1))
        snap = engine.snapshot()  # clock has not advanced
        assert snap.uptime_seconds == 0.0
        assert snap.events_per_second == 0.0


# ──────────────────────────────────────────────────────────────
# Reset
# ──────────────────────────────────────────────────────────────
class TestReset:
    def test_reset_clears_state(self, bus):
        engine = _engine(bus).start()
        bus.publish(_event(event_type="entry", visitor=1))
        engine.reset()
        snap = engine.snapshot()
        assert snap.processed_events == 0
        assert snap.visitor_count == 0
        assert snap.last_event_timestamp is None

    def test_reset_keeps_subscription(self, bus):
        engine = _engine(bus).start()
        engine.reset()
        bus.publish(_event(event_type="entry", visitor=1))
        assert engine.snapshot().visitor_count == 1

    def test_reset_restarts_throughput_window(self, bus):
        clock = _Clock(0.0)
        engine = _engine(bus, clock=clock).start()
        bus.publish(_event(event_type="entry", visitor=1))
        clock.now = 100.0
        engine.reset()
        bus.publish(_event(event_type="entry", visitor=2))
        clock.now = 101.0
        snap = engine.snapshot()
        assert snap.uptime_seconds == pytest.approx(1.0)
        assert snap.processed_events == 1


# ──────────────────────────────────────────────────────────────
# Window filtering
# ──────────────────────────────────────────────────────────────
class TestWindowFiltering:
    def test_time_window_filters(self, bus):
        engine = _engine(bus).start()
        bus.publish(_event(event_type="entry", visitor=1, timestamp=BASE_TS))
        bus.publish(
            _event(
                event_type="entry",
                visitor=2,
                timestamp=BASE_TS + timedelta(hours=2),
            )
        )
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        snap = engine.snapshot(window)
        assert snap.visitor_count == 1
        assert snap.considered_events == 1
        # processed remains the lifetime count regardless of the window.
        assert snap.processed_events == 2

    def test_source_window_filters(self, bus):
        engine = _engine(bus).start()
        bus.publish(_event(event_type="entry", visitor=1, source="x"))
        bus.publish(_event(event_type="entry", visitor=2, source="y"))
        snap = engine.snapshot(AnalyticsWindow(sources=("x",)))
        assert snap.visitor_count == 1


# ──────────────────────────────────────────────────────────────
# Replay bootstrap
# ──────────────────────────────────────────────────────────────
class TestBootstrap:
    def test_bootstrap_seeds_state(self, bus):
        repo = _FakeRepository()
        repo.add(_event(event_type="entry", visitor=1))
        repo.add(_event(event_type="purchase", visitor=1))
        engine = _engine(bus, repository=repo)
        ingested = engine.bootstrap()
        assert ingested == 2
        snap = engine.snapshot()
        assert snap.visitor_count == 1
        assert snap.purchase_count == 1

    def test_bootstrap_then_live(self, bus):
        repo = _FakeRepository()
        repo.add(_event(event_type="entry", visitor=1))
        engine = _engine(bus, repository=repo).start()
        engine.bootstrap()
        bus.publish(_event(event_type="entry", visitor=2))
        assert engine.snapshot().visitor_count == 2

    def test_bootstrap_respects_window(self, bus):
        repo = _FakeRepository()
        repo.add(_event(event_type="entry", visitor=1, source="x"))
        repo.add(_event(event_type="entry", visitor=2, source="y"))
        engine = _engine(bus, repository=repo)
        engine.bootstrap(AnalyticsWindow(sources=("x",)))
        assert engine.snapshot().visitor_count == 1

    def test_bootstrap_without_repository_raises(self, bus):
        engine = _engine(bus)
        with pytest.raises(RuntimeError):
            engine.bootstrap()

    def test_bootstrap_translates_storage_error(self, bus):
        repo = _FakeRepository()
        repo.fail = ReadError("db exploded")
        engine = _engine(bus, repository=repo)
        with pytest.raises(DataAccessError):
            engine.bootstrap()

    def test_bootstrap_preserves_cause(self, bus):
        repo = _FakeRepository()
        original = ReadError("db exploded")
        repo.fail = original
        engine = _engine(bus, repository=repo)
        try:
            engine.bootstrap()
        except DataAccessError as exc:
            assert exc.__cause__ is original
        else:  # pragma: no cover
            pytest.fail("expected DataAccessError")


# ──────────────────────────────────────────────────────────────
# Configuration validation
# ──────────────────────────────────────────────────────────────
class TestConfiguration:
    def test_rejects_no_event_types(self, bus):
        with pytest.raises(ValueError):
            EventRealtimeAnalytics(bus, event_types=())

    def test_rejects_non_event_type(self, bus):
        with pytest.raises(TypeError):
            EventRealtimeAnalytics(bus, event_types=(int,))  # type: ignore[arg-type]

    def test_rejects_empty_purchase_type(self, bus):
        with pytest.raises(ValueError):
            _engine(bus, purchase_type="")

    def test_rejects_empty_zone_key(self, bus):
        with pytest.raises(ValueError):
            _engine(bus, zone_key="")

    def test_custom_purchase_type(self, bus):
        engine = _engine(bus, purchase_type="bought").start()
        bus.publish(_event(event_type="bought", zone="a", visitor=1))
        a = engine.snapshot().zones.zone("a")
        assert a is not None
        assert a.purchase_count == 1


# ──────────────────────────────────────────────────────────────
# Thread safety (concurrent publishers, ordered ingest)
# ──────────────────────────────────────────────────────────────
class TestThreadSafety:
    def test_concurrent_publishers_no_lost_events(self, bus):
        engine = _engine(bus).start()
        per_thread = 200
        threads_n = 8

        def publish() -> None:
            for _ in range(per_thread):
                bus.publish(_event(event_type="entry", visitor=1))

        threads = [threading.Thread(target=publish) for _ in range(threads_n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        snap = engine.snapshot()
        assert snap.processed_events == per_thread * threads_n
        assert snap.visitor_count == per_thread * threads_n

    def test_snapshot_during_publishing_is_consistent(self, bus):
        engine = _engine(bus).start()

        def publish() -> None:
            for _ in range(500):
                bus.publish(_event(event_type="entry", visitor=1))

        writer = threading.Thread(target=publish)
        writer.start()
        try:
            # Take snapshots concurrently with ingestion; each must be internally
            # consistent regardless of the in-flight events.
            for _ in range(50):
                snap = engine.snapshot()
                assert snap.considered_events <= snap.processed_events
                assert snap.visitor_count == snap.conversion.visitors
        finally:
            writer.join()
        final = engine.snapshot()
        assert final.processed_events == 500
        assert final.visitor_count == 500


# ──────────────────────────────────────────────────────────────
# Read-only in-memory view
# ──────────────────────────────────────────────────────────────
class TestReadOnlyView:
    def test_snapshot_does_not_consume_repository(self, bus):
        # The engine never writes to its bootstrap repository.
        repo = _FakeRepository()
        repo.add(_event(event_type="entry", visitor=1))
        engine = _engine(bus, repository=repo)
        engine.bootstrap()
        before = len(repo._events)
        engine.snapshot()
        assert len(repo._events) == before


# ──────────────────────────────────────────────────────────────
# Factory / façade composition
# ──────────────────────────────────────────────────────────────
class TestComposition:
    def test_build_returns_abstraction(self, bus):
        rt = build_realtime_analytics(bus, event_types=(Event,))
        assert isinstance(rt, RealtimeAnalytics)

    def test_build_can_start(self, bus):
        rt = build_realtime_analytics(bus, event_types=(Event,), start=True)
        assert rt.is_running is True
        rt.close()

    def test_engine_realtime_method(self, bus):
        repo = _FakeRepository()
        repo.add(_event(event_type="entry", visitor=1))
        engine = AnalyticsEngine(repo)
        rt = engine.realtime(bus, event_types=(Event,))
        rt.bootstrap()
        assert rt.snapshot().visitor_count == 1

    def test_engine_realtime_uses_repository_for_bootstrap(self, bus):
        repo = _FakeRepository()
        repo.add(_event(event_type="purchase", visitor=1))
        engine = AnalyticsEngine(repo)
        rt = engine.realtime(bus, event_types=(Event,), start=True)
        try:
            rt.bootstrap()
            bus.publish(_event(event_type="entry", visitor=2))
            snap = rt.snapshot()
            assert snap.purchase_count == 1
            assert snap.visitor_count == 1
        finally:
            rt.close()


# ──────────────────────────────────────────────────────────────
# Read-only view rejects writes (internal invariant)
# ──────────────────────────────────────────────────────────────
class TestViewWriteRejection:
    def test_view_is_read_only(self, bus):
        from analytics.realtime.event_realtime_analytics import (
            _FrozenEventView,
        )

        view = _FrozenEventView((), {})
        with pytest.raises(WriteError):
            view.save(_event())
        with pytest.raises(WriteError):
            view.save_many([_event()])


# ──────────────────────────────────────────────────────────────
# Bounded memory (ring-buffer retention)
# ──────────────────────────────────────────────────────────────
class TestBoundedMemory:
    def test_default_is_bounded(self, bus):
        engine = _engine(bus)
        assert engine._max_events == DEFAULT_MAX_EVENTS

    def test_ring_buffer_bounds_retained_events(self, bus):
        engine = _engine(bus, max_events=3).start()
        for _ in range(10):
            bus.publish(_event(event_type="entry", visitor=1))
        snap = engine.snapshot()
        # Only the last 3 events are retained, but the lifetime processed
        # counter still reflects every ingested event.
        assert snap.considered_events == 3
        assert snap.visitor_count == 3
        assert snap.processed_events == 10
        # The internal buffer never exceeds its bound.
        assert len(engine._events) == 3

    def test_eviction_keeps_type_counts_consistent(self, bus):
        # Buffer of 2: after 2 entries then 1 purchase, the oldest entry is
        # evicted, so the retained window is [entry, purchase].
        engine = _engine(bus, max_events=2).start()
        bus.publish(_event(event_type="entry", visitor=1))
        bus.publish(_event(event_type="entry", visitor=2))
        bus.publish(_event(event_type="purchase", visitor=2))
        snap = engine.snapshot()
        assert snap.visitor_count == 1
        assert snap.purchase_count == 1
        assert snap.considered_events == 2
        assert snap.processed_events == 3

    def test_unbounded_when_none(self, bus):
        engine = _engine(bus, max_events=None).start()
        for _ in range(50):
            bus.publish(_event(event_type="entry", visitor=1))
        snap = engine.snapshot()
        assert snap.visitor_count == 50
        assert snap.considered_events == 50

    def test_reset_clears_bounded_buffer(self, bus):
        engine = _engine(bus, max_events=3).start()
        for _ in range(5):
            bus.publish(_event(event_type="entry", visitor=1))
        engine.reset()
        assert engine.snapshot().processed_events == 0
        assert len(engine._events) == 0

    def test_rejects_non_positive_max_events(self, bus):
        with pytest.raises(ValueError):
            _engine(bus, max_events=0)
        with pytest.raises(ValueError):
            _engine(bus, max_events=-1)

    def test_bootstrap_respects_bound(self, bus):
        repo = _FakeRepository()
        for _ in range(10):
            repo.add(_event(event_type="entry", visitor=1))
        engine = _engine(bus, repository=repo, max_events=4)
        ingested = engine.bootstrap()
        # Every historical event is streamed, but only the bound is retained.
        assert ingested == 10
        assert engine.snapshot().considered_events == 4
