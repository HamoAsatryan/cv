"""
tests/analytics/test_conversion_analytics.py
---------------------------------------------
Unit tests for the Analytics Engine's first milestone: conversion rate
(PLATFORM_ARCHITECTURE §1.4; IMPLEMENTATION_PLAN_V2 Milestone 4).

Layered like the storage suite:

* **Value objects** — ``AnalyticsWindow`` and ``ConversionReport`` contracts
  (defaults, immutability, validation, derived properties).
* **Port structure** — ``ConversionAnalytics`` is abstract with the declared
  method surface; incomplete subclasses cannot be instantiated.
* **Behavioral contract** — ``EventConversionAnalytics`` over a fake
  ``EventRepository``: correct rate math, empty-dataset edge case, anomalous
  rate > 1.0, count reporting, window/source/time forwarding into the query,
  injectable event types, and storage-error translation to ``DataAccessError``.

The fake repository reads only through the ``EventRepository`` interface, so
these tests prove the analytics engine depends solely on that abstraction (no
concrete backend), exercising it exactly as any real backend would be.
"""

from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4

import pytest

from analytics import (
    AnalyticsError,
    AnalyticsWindow,
    ConversionAnalytics,
    ConversionReport,
    DataAccessError,
    EventConversionAnalytics,
    build_conversion_analytics,
)
from analytics.factory import AnalyticsEngine
from event import Event
from event_bus import EventBus
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import EventQuery, Page
from storage.ports.errors import ReadError, StorageError

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


# ──────────────────────────────────────────────────────────────
# Test doubles
# ──────────────────────────────────────────────────────────────
class _FakeRepository(EventRepository):
    """
    In-memory repository that applies ``EventQuery`` filters, used to exercise
    the analytics engine purely through the ``EventRepository`` abstraction.

    Records every ``EventQuery`` handed to ``count`` so tests can assert that a
    window is faithfully translated into the query the analytics engine issues.
    """

    def __init__(self) -> None:
        self._events: list[Event] = []
        self.count_queries: list[EventQuery] = []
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

    def count(self, query: EventQuery) -> int:
        self.count_queries.append(query)
        if self.fail is not None:
            raise self.fail
        return sum(1 for e in self._events if self._matches(e, query))

    # ── Unused-by-analytics surface (kept minimal but valid) ───────────────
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

    def stream(self, query: EventQuery):  # pragma: no cover
        yield from (e for e in self._events if self._matches(e, query))

    def replay(self, query, bus: EventBus, rate=None) -> int:  # pragma: no cover
        return 0

    def health_check(self) -> HealthStatus:  # pragma: no cover
        return HealthStatus.HEALTHY

    def close(self) -> None:  # pragma: no cover
        return None


def _event(
    event_type: str,
    *,
    source: str = "cam",
    timestamp: Optional[datetime] = None,
) -> Event:
    kwargs: dict = {}
    if timestamp is not None:
        kwargs["timestamp"] = timestamp
    return Event(event_type=event_type, source=source, **kwargs)


def _populate(repo: _FakeRepository, *, entries: int, purchases: int, exits: int = 0):
    for _ in range(entries):
        repo.add(_event("entry"))
    for _ in range(purchases):
        repo.add(_event("purchase"))
    for _ in range(exits):
        repo.add(_event("exit"))
    return repo


@pytest.fixture
def repo() -> _FakeRepository:
    return _FakeRepository()


# ──────────────────────────────────────────────────────────────
# AnalyticsWindow value object
# ──────────────────────────────────────────────────────────────
class TestAnalyticsWindow:
    def test_defaults_select_everything(self):
        w = AnalyticsWindow()
        assert w.time_from is None
        assert w.time_to is None
        assert w.sources == ()

    def test_sources_coerced_to_tuple(self):
        w = AnalyticsWindow(sources=["a", "b"])
        assert w.sources == ("a", "b")

    def test_is_immutable(self):
        w = AnalyticsWindow()
        with pytest.raises(Exception):
            w.time_from = BASE_TS  # type: ignore[misc]

    def test_is_hashable(self):
        assert hash(AnalyticsWindow(sources=("a",))) is not None

    def test_inverted_time_window_rejected(self):
        with pytest.raises(ValueError):
            AnalyticsWindow(time_from=BASE_TS + timedelta(hours=1), time_to=BASE_TS)

    def test_equal_bounds_allowed(self):
        w = AnalyticsWindow(time_from=BASE_TS, time_to=BASE_TS)
        assert w.time_from == w.time_to

    def test_all_time_helper(self):
        w = AnalyticsWindow.all_time(sources=["entrance"])
        assert w.time_from is None
        assert w.time_to is None
        assert w.sources == ("entrance",)


# ──────────────────────────────────────────────────────────────
# ConversionReport value object
# ──────────────────────────────────────────────────────────────
class TestConversionReport:
    def test_holds_values(self):
        report = ConversionReport(
            window=AnalyticsWindow(),
            visitors=10,
            purchases=3,
            exits=8,
            conversion_rate=0.3,
        )
        assert report.visitors == 10
        assert report.purchases == 3
        assert report.exits == 8
        assert report.conversion_rate == 0.3

    def test_percentage(self):
        report = ConversionReport(
            window=AnalyticsWindow(),
            visitors=4,
            purchases=1,
            exits=0,
            conversion_rate=0.25,
        )
        assert report.conversion_percentage == 25.0

    def test_is_immutable(self):
        report = ConversionReport(
            window=AnalyticsWindow(),
            visitors=1,
            purchases=0,
            exits=0,
            conversion_rate=0.0,
        )
        with pytest.raises(Exception):
            report.visitors = 2  # type: ignore[misc]

    def test_rejects_negative_counts(self):
        with pytest.raises(ValueError):
            ConversionReport(
                window=AnalyticsWindow(),
                visitors=-1,
                purchases=0,
                exits=0,
                conversion_rate=0.0,
            )

    def test_rejects_inconsistent_rate(self):
        with pytest.raises(ValueError):
            ConversionReport(
                window=AnalyticsWindow(),
                visitors=10,
                purchases=3,
                exits=0,
                conversion_rate=0.9,  # should be 0.3
            )

    def test_zero_visitors_requires_zero_rate(self):
        # Consistent: with no visitors the only valid rate is 0.0.
        ConversionReport(
            window=AnalyticsWindow(),
            visitors=0,
            purchases=5,
            exits=0,
            conversion_rate=0.0,
        )
        with pytest.raises(ValueError):
            ConversionReport(
                window=AnalyticsWindow(),
                visitors=0,
                purchases=5,
                exits=0,
                conversion_rate=1.0,
            )


# ──────────────────────────────────────────────────────────────
# Port structure
# ──────────────────────────────────────────────────────────────
class TestPortStructure:
    def test_port_is_abstract(self):
        with pytest.raises(TypeError):
            ConversionAnalytics()  # type: ignore[abstract]

    def test_declares_method_surface(self):
        assert "conversion_rate" in ConversionAnalytics.__abstractmethods__

    def test_incomplete_subclass_cannot_instantiate(self):
        class Partial(ConversionAnalytics):
            pass

        with pytest.raises(TypeError):
            Partial()  # type: ignore[abstract]

    def test_conversion_rate_window_defaults_to_none(self):
        sig = inspect.signature(ConversionAnalytics.conversion_rate)
        assert sig.parameters["window"].default is None

    def test_implementation_is_a_conversion_analytics(self, repo):
        assert isinstance(EventConversionAnalytics(repo), ConversionAnalytics)


# ──────────────────────────────────────────────────────────────
# Conversion-rate computation
# ──────────────────────────────────────────────────────────────
class TestConversionRate:
    def test_basic_rate(self, repo):
        _populate(repo, entries=10, purchases=3, exits=8)
        report = EventConversionAnalytics(repo).conversion_rate()
        assert report.visitors == 10
        assert report.purchases == 3
        assert report.exits == 8
        assert report.conversion_rate == pytest.approx(0.3)

    def test_empty_dataset_is_zero_not_error(self, repo):
        report = EventConversionAnalytics(repo).conversion_rate()
        assert report.visitors == 0
        assert report.purchases == 0
        assert report.conversion_rate == 0.0

    def test_purchases_without_visitors_is_zero(self, repo):
        _populate(repo, entries=0, purchases=4)
        report = EventConversionAnalytics(repo).conversion_rate()
        assert report.visitors == 0
        assert report.purchases == 4
        assert report.conversion_rate == 0.0

    def test_full_conversion(self, repo):
        _populate(repo, entries=5, purchases=5)
        report = EventConversionAnalytics(repo).conversion_rate()
        assert report.conversion_rate == pytest.approx(1.0)
        assert report.conversion_percentage == pytest.approx(100.0)

    def test_anomalous_rate_above_one_is_preserved(self, repo):
        # More purchases than recorded visitors (a data anomaly): the raw ratio
        # is surfaced, not silently clamped.
        _populate(repo, entries=2, purchases=3)
        report = EventConversionAnalytics(repo).conversion_rate()
        assert report.conversion_rate == pytest.approx(1.5)

    def test_none_window_counts_all_events(self, repo):
        _populate(repo, entries=3, purchases=1)
        report = EventConversionAnalytics(repo).conversion_rate(None)
        assert report.visitors == 3
        assert report.window == AnalyticsWindow()


# ──────────────────────────────────────────────────────────────
# Window / source / time forwarding into the repository query
# ──────────────────────────────────────────────────────────────
class TestQueryTranslation:
    def test_issues_one_count_per_event_type(self, repo):
        EventConversionAnalytics(repo).conversion_rate()
        types = {q.event_types for q in repo.count_queries}
        assert types == {("entry",), ("purchase",), ("exit",)}

    def test_forwards_time_window(self, repo):
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        EventConversionAnalytics(repo).conversion_rate(window)
        for q in repo.count_queries:
            assert q.time_from == window.time_from
            assert q.time_to == window.time_to

    def test_forwards_sources(self, repo):
        window = AnalyticsWindow(sources=("entrance_camera",))
        EventConversionAnalytics(repo).conversion_rate(window)
        for q in repo.count_queries:
            assert q.sources == ("entrance_camera",)

    def test_time_window_actually_filters(self, repo):
        repo.add(_event("entry", timestamp=BASE_TS))
        repo.add(_event("entry", timestamp=BASE_TS + timedelta(hours=2)))
        repo.add(_event("purchase", timestamp=BASE_TS))
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        report = EventConversionAnalytics(repo).conversion_rate(window)
        assert report.visitors == 1
        assert report.purchases == 1
        assert report.conversion_rate == pytest.approx(1.0)

    def test_source_filter_actually_filters(self, repo):
        repo.add(_event("entry", source="a"))
        repo.add(_event("entry", source="b"))
        repo.add(_event("purchase", source="a"))
        report = EventConversionAnalytics(repo).conversion_rate(
            AnalyticsWindow(sources=("a",))
        )
        assert report.visitors == 1
        assert report.purchases == 1


# ──────────────────────────────────────────────────────────────
# Injectable event types
# ──────────────────────────────────────────────────────────────
class TestInjectableTypes:
    def test_custom_event_types(self, repo):
        repo.add(_event("arrived"))
        repo.add(_event("arrived"))
        repo.add(_event("bought"))
        analytics = EventConversionAnalytics(
            repo,
            entry_type="arrived",
            purchase_type="bought",
            exit_type="left",
        )
        report = analytics.conversion_rate()
        assert report.visitors == 2
        assert report.purchases == 1
        assert report.conversion_rate == pytest.approx(0.5)

    def test_rejects_empty_event_type(self, repo):
        with pytest.raises(ValueError):
            EventConversionAnalytics(repo, entry_type="")


# ──────────────────────────────────────────────────────────────
# Error translation (§16-style boundary translation)
# ──────────────────────────────────────────────────────────────
class TestErrorTranslation:
    def test_storage_error_becomes_data_access_error(self, repo):
        repo.fail = ReadError("db exploded")
        with pytest.raises(DataAccessError):
            EventConversionAnalytics(repo).conversion_rate()

    def test_data_access_error_is_an_analytics_error(self, repo):
        repo.fail = ReadError("db exploded")
        with pytest.raises(AnalyticsError):
            EventConversionAnalytics(repo).conversion_rate()

    def test_original_storage_error_preserved_as_cause(self, repo):
        original = ReadError("db exploded")
        repo.fail = original
        try:
            EventConversionAnalytics(repo).conversion_rate()
        except DataAccessError as exc:
            assert exc.__cause__ is original
        else:  # pragma: no cover - the call must raise
            pytest.fail("expected DataAccessError")


# ──────────────────────────────────────────────────────────────
# Factory / façade composition
# ──────────────────────────────────────────────────────────────
class TestComposition:
    def test_build_returns_the_abstraction(self, repo):
        analytics = build_conversion_analytics(repo)
        assert isinstance(analytics, ConversionAnalytics)

    def test_build_passes_custom_types(self, repo):
        repo.add(_event("arrived"))
        analytics = build_conversion_analytics(repo, entry_type="arrived")
        assert analytics.conversion_rate().visitors == 1

    def test_engine_exposes_conversion_abstraction(self, repo):
        engine = AnalyticsEngine(repo)
        assert isinstance(engine.conversion, ConversionAnalytics)

    def test_engine_conversion_works(self, repo):
        _populate(repo, entries=4, purchases=2)
        engine = AnalyticsEngine(repo)
        assert engine.conversion.conversion_rate().conversion_rate == pytest.approx(
            0.5
        )

    def test_engine_accepts_injected_conversion(self, repo):
        sentinel = EventConversionAnalytics(repo)
        engine = AnalyticsEngine(repo, conversion=sentinel)
        assert engine.conversion is sentinel


# ──────────────────────────────────────────────────────────────
# Read-only guarantee
# ──────────────────────────────────────────────────────────────
class TestReadOnly:
    def test_conversion_does_not_write(self, repo):
        _populate(repo, entries=3, purchases=1)
        before = len(repo._events)
        EventConversionAnalytics(repo).conversion_rate()
        assert len(repo._events) == before

    def test_missing_event_lookup_untouched(self, repo):
        # The analytics engine never issues point lookups; sanity check the fake.
        assert repo.get(uuid4()) is None
