"""
tests/analytics/test_dwell_time_analytics.py
---------------------------------------------
Unit tests for the Analytics Engine's third milestone: dwell time
(PLATFORM_ARCHITECTURE §1.4; IMPLEMENTATION_PLAN_V2 Milestone 4).

Layered like the conversion / heatmap suites:

* **Value objects** — ``SourceDwellTime`` and ``DwellTimeReport`` contracts
  (defaults, immutability, validation, derived helpers).
* **Port structure** — ``DwellTimeAnalytics`` is abstract with the declared
  method surface; incomplete subclasses cannot be instantiated.
* **Behavioral contract** — ``EventDwellTimeAnalytics`` over a fake
  ``EventRepository``: correct average/median/min/max/percentile math,
  per-source statistics, empty-dataset edge case, graceful skipping of events
  without dwell values, injectable dwell key, window/source/type/percentile
  forwarding into the query, and storage-error translation to
  ``DataAccessError``.

The fake repository reads only through the ``EventRepository`` interface, so
these tests prove the analytics engine depends solely on that abstraction (no
concrete backend), exercising it exactly as any real backend would be.
"""

from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

import pytest

from analytics import (
    AnalyticsError,
    AnalyticsWindow,
    DataAccessError,
    DwellTimeAnalytics,
    DwellTimeReport,
    EventDwellTimeAnalytics,
    SourceDwellTime,
    build_dwell_time_analytics,
)
from analytics.factory import AnalyticsEngine
from analytics.ports.dwell_time import DEFAULT_PERCENTILES
from event import Event
from event_bus import EventBus
from storage.ports.errors import ReadError, StorageError
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import EventQuery, Page

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)
DWELL_KEY = "cashier_seconds"


# ──────────────────────────────────────────────────────────────
# Test doubles
# ──────────────────────────────────────────────────────────────
class _FakeRepository(EventRepository):
    """
    In-memory repository that applies ``EventQuery`` filters, used to exercise
    the analytics engine purely through the ``EventRepository`` abstraction.

    Records every ``EventQuery`` handed to ``stream`` so tests can assert that a
    window / type filter is faithfully translated into the issued query.
    """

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

    def count(self, query: EventQuery) -> int:  # pragma: no cover
        return sum(1 for e in self._events if self._matches(e, query))

    def replay(self, query, bus: EventBus, rate=None) -> int:  # pragma: no cover
        return 0

    def health_check(self) -> HealthStatus:  # pragma: no cover
        return HealthStatus.HEALTHY

    def close(self) -> None:  # pragma: no cover
        return None


def _event(
    *,
    dwell: Any = None,
    dwell_key: str = DWELL_KEY,
    event_type: str = "purchase",
    source: str = "cam",
    timestamp: Optional[datetime] = None,
) -> Event:
    payload: dict[str, Any] = {}
    if dwell is not None:
        payload[dwell_key] = dwell
    kwargs: dict[str, Any] = {"payload": payload}
    if timestamp is not None:
        kwargs["timestamp"] = timestamp
    return Event(event_type=event_type, source=source, **kwargs)


@pytest.fixture
def repo() -> _FakeRepository:
    return _FakeRepository()


# ──────────────────────────────────────────────────────────────
# SourceDwellTime value object
# ──────────────────────────────────────────────────────────────
class TestSourceDwellTime:
    def test_holds_values(self):
        s = SourceDwellTime(
            source="cam",
            sample_count=2,
            total_seconds=30.0,
            average_seconds=15.0,
            minimum_seconds=10.0,
            maximum_seconds=20.0,
            median_seconds=15.0,
        )
        assert s.source == "cam"
        assert s.sample_count == 2
        assert s.average_seconds == 15.0

    def test_is_immutable(self):
        s = SourceDwellTime(
            source="cam",
            sample_count=1,
            total_seconds=5.0,
            average_seconds=5.0,
            minimum_seconds=5.0,
            maximum_seconds=5.0,
            median_seconds=5.0,
        )
        with pytest.raises(Exception):
            s.sample_count = 2  # type: ignore[misc]

    def test_is_hashable(self):
        s = SourceDwellTime(
            source="cam",
            sample_count=1,
            total_seconds=5.0,
            average_seconds=5.0,
            minimum_seconds=5.0,
            maximum_seconds=5.0,
            median_seconds=5.0,
        )
        assert hash(s) is not None

    def test_rejects_empty_source(self):
        with pytest.raises(ValueError):
            SourceDwellTime(
                source="",
                sample_count=1,
                total_seconds=5.0,
                average_seconds=5.0,
                minimum_seconds=5.0,
                maximum_seconds=5.0,
                median_seconds=5.0,
            )

    def test_rejects_negative_count(self):
        with pytest.raises(ValueError):
            SourceDwellTime(
                source="cam",
                sample_count=-1,
                total_seconds=0.0,
                average_seconds=0.0,
                minimum_seconds=0.0,
                maximum_seconds=0.0,
                median_seconds=0.0,
            )

    def test_rejects_inconsistent_total(self):
        with pytest.raises(ValueError):
            SourceDwellTime(
                source="cam",
                sample_count=2,
                total_seconds=99.0,  # should be 30
                average_seconds=15.0,
                minimum_seconds=10.0,
                maximum_seconds=20.0,
                median_seconds=15.0,
            )

    def test_rejects_average_outside_bounds(self):
        with pytest.raises(ValueError):
            SourceDwellTime(
                source="cam",
                sample_count=2,
                total_seconds=50.0,
                average_seconds=25.0,  # above max
                minimum_seconds=10.0,
                maximum_seconds=20.0,
                median_seconds=15.0,
            )

    def test_zero_samples_requires_zeros(self):
        SourceDwellTime(
            source="cam",
            sample_count=0,
            total_seconds=0.0,
            average_seconds=0.0,
            minimum_seconds=0.0,
            maximum_seconds=0.0,
            median_seconds=0.0,
        )
        with pytest.raises(ValueError):
            SourceDwellTime(
                source="cam",
                sample_count=0,
                total_seconds=1.0,
                average_seconds=0.0,
                minimum_seconds=0.0,
                maximum_seconds=0.0,
                median_seconds=0.0,
            )


# ──────────────────────────────────────────────────────────────
# DwellTimeReport value object
# ──────────────────────────────────────────────────────────────
class TestDwellTimeReport:
    def _report(self, **overrides: Any) -> DwellTimeReport:
        base: dict[str, Any] = dict(
            window=AnalyticsWindow(),
            considered_events=3,
            sample_count=3,
            total_seconds=30.0,
            average_seconds=10.0,
            median_seconds=10.0,
            minimum_seconds=5.0,
            maximum_seconds=15.0,
            percentiles=((50.0, 10.0), (90.0, 14.0)),
            per_source=(
                SourceDwellTime(
                    source="cam",
                    sample_count=3,
                    total_seconds=30.0,
                    average_seconds=10.0,
                    minimum_seconds=5.0,
                    maximum_seconds=15.0,
                    median_seconds=10.0,
                ),
            ),
        )
        base.update(overrides)
        return DwellTimeReport(**base)

    def test_holds_values(self):
        report = self._report()
        assert report.sample_count == 3
        assert report.average_seconds == 10.0
        assert report.is_empty is False

    def test_percentile_lookup(self):
        report = self._report()
        assert report.percentile(50.0) == 10.0
        assert report.percentile(90.0) == 14.0

    def test_percentile_lookup_missing_raises(self):
        report = self._report()
        with pytest.raises(KeyError):
            report.percentile(99.0)

    def test_source_lookup(self):
        report = self._report()
        summary = report.source("cam")
        assert summary is not None
        assert summary.sample_count == 3
        assert report.source("absent") is None

    def test_is_immutable(self):
        report = self._report()
        with pytest.raises(Exception):
            report.sample_count = 9  # type: ignore[misc]

    def test_is_hashable(self):
        assert hash(self._report()) is not None

    def test_rejects_sample_exceeding_considered(self):
        with pytest.raises(ValueError):
            self._report(considered_events=1, sample_count=3)

    def test_rejects_inconsistent_total(self):
        with pytest.raises(ValueError):
            self._report(total_seconds=99.0)

    def test_rejects_percentile_out_of_range(self):
        with pytest.raises(ValueError):
            self._report(percentiles=((150.0, 10.0),))

    def test_rejects_percentile_value_outside_bounds(self):
        with pytest.raises(ValueError):
            self._report(percentiles=((50.0, 999.0),))

    def test_rejects_unsorted_percentiles(self):
        with pytest.raises(ValueError):
            self._report(percentiles=((90.0, 14.0), (50.0, 10.0)))

    def test_rejects_per_source_count_mismatch(self):
        bad = SourceDwellTime(
            source="cam",
            sample_count=2,
            total_seconds=30.0,
            average_seconds=15.0,
            minimum_seconds=5.0,
            maximum_seconds=15.0,
            median_seconds=15.0,
        )
        with pytest.raises(ValueError):
            self._report(per_source=(bad,))

    def test_rejects_duplicate_sources(self):
        one = SourceDwellTime(
            source="cam",
            sample_count=1,
            total_seconds=10.0,
            average_seconds=10.0,
            minimum_seconds=10.0,
            maximum_seconds=10.0,
            median_seconds=10.0,
        )
        two = SourceDwellTime(
            source="cam",
            sample_count=2,
            total_seconds=20.0,
            average_seconds=10.0,
            minimum_seconds=5.0,
            maximum_seconds=15.0,
            median_seconds=10.0,
        )
        with pytest.raises(ValueError):
            self._report(per_source=(one, two))

    def test_empty_report_valid(self):
        report = DwellTimeReport(
            window=AnalyticsWindow(),
            considered_events=0,
            sample_count=0,
            total_seconds=0.0,
            average_seconds=0.0,
            median_seconds=0.0,
            minimum_seconds=0.0,
            maximum_seconds=0.0,
            percentiles=((50.0, 0.0),),
            per_source=(),
        )
        assert report.is_empty is True
        assert report.percentile(50.0) == 0.0

    def test_empty_report_requires_zero_stats(self):
        with pytest.raises(ValueError):
            DwellTimeReport(
                window=AnalyticsWindow(),
                considered_events=0,
                sample_count=0,
                total_seconds=0.0,
                average_seconds=1.0,  # must be 0 with no samples
                median_seconds=0.0,
                minimum_seconds=0.0,
                maximum_seconds=0.0,
                percentiles=(),
                per_source=(),
            )


# ──────────────────────────────────────────────────────────────
# Port structure
# ──────────────────────────────────────────────────────────────
class TestPortStructure:
    def test_port_is_abstract(self):
        with pytest.raises(TypeError):
            DwellTimeAnalytics()  # type: ignore[abstract]

    def test_declares_method_surface(self):
        assert "dwell_time" in DwellTimeAnalytics.__abstractmethods__

    def test_incomplete_subclass_cannot_instantiate(self):
        class Partial(DwellTimeAnalytics):
            pass

        with pytest.raises(TypeError):
            Partial()  # type: ignore[abstract]

    def test_window_defaults_to_none(self):
        sig = inspect.signature(DwellTimeAnalytics.dwell_time)
        assert sig.parameters["window"].default is None
        assert sig.parameters["event_types"].default is None
        assert sig.parameters["percentiles"].default is None

    def test_implementation_is_a_dwell_time_analytics(self, repo):
        assert isinstance(
            EventDwellTimeAnalytics(repo), DwellTimeAnalytics
        )


# ──────────────────────────────────────────────────────────────
# Dwell-time computation
# ──────────────────────────────────────────────────────────────
class TestDwellTimeComputation:
    def test_basic_statistics(self, repo):
        for value in (10.0, 20.0, 30.0):
            repo.add(_event(dwell=value))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.sample_count == 3
        assert report.considered_events == 3
        assert report.total_seconds == pytest.approx(60.0)
        assert report.average_seconds == pytest.approx(20.0)
        assert report.minimum_seconds == pytest.approx(10.0)
        assert report.maximum_seconds == pytest.approx(30.0)
        assert report.median_seconds == pytest.approx(20.0)

    def test_median_even_count_interpolates(self, repo):
        for value in (10.0, 20.0, 30.0, 40.0):
            repo.add(_event(dwell=value))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        # Linear method over [10,20,30,40]: P50 rank 1.5 -> 25.0.
        assert report.median_seconds == pytest.approx(25.0)

    def test_single_sample(self, repo):
        repo.add(_event(dwell=12.5))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.sample_count == 1
        assert report.average_seconds == pytest.approx(12.5)
        assert report.median_seconds == pytest.approx(12.5)
        assert report.minimum_seconds == pytest.approx(12.5)
        assert report.maximum_seconds == pytest.approx(12.5)
        assert report.percentile(99.0) == pytest.approx(12.5)

    def test_percentiles_default_set(self, repo):
        for value in range(1, 101):
            repo.add(_event(dwell=float(value)))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        computed = {p for p, _ in report.percentiles}
        assert computed == set(DEFAULT_PERCENTILES)
        # Linear interpolation over 1..100: P50 rank 49.5 -> 50.5.
        assert report.percentile(50.0) == pytest.approx(50.5)
        assert report.percentile(90.0) == pytest.approx(90.1)

    def test_custom_percentiles(self, repo):
        for value in (10.0, 20.0, 30.0, 40.0, 50.0):
            repo.add(_event(dwell=value))
        report = EventDwellTimeAnalytics(repo).dwell_time(
            percentiles=[0.0, 100.0, 25.0]
        )
        # Sorted + deduped.
        assert [p for p, _ in report.percentiles] == [0.0, 25.0, 100.0]
        assert report.percentile(0.0) == pytest.approx(10.0)
        assert report.percentile(100.0) == pytest.approx(50.0)

    def test_percentiles_deduplicated(self, repo):
        repo.add(_event(dwell=5.0))
        report = EventDwellTimeAnalytics(repo).dwell_time(
            percentiles=[50.0, 50.0, 50.0]
        )
        assert [p for p, _ in report.percentiles] == [50.0]


# ──────────────────────────────────────────────────────────────
# Edge cases / graceful extraction
# ──────────────────────────────────────────────────────────────
class TestEdgeCases:
    def test_empty_dataset_is_zero_not_error(self, repo):
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.is_empty is True
        assert report.sample_count == 0
        assert report.average_seconds == 0.0
        assert report.median_seconds == 0.0
        assert report.per_source == ()
        assert report.percentile(50.0) == 0.0

    def test_events_without_dwell_are_considered_not_sampled(self, repo):
        repo.add(_event(dwell=10.0))
        repo.add(_event(dwell=None))  # no dwell field
        repo.add(_event(dwell=None, event_type="entry"))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.considered_events == 3
        assert report.sample_count == 1
        assert report.average_seconds == pytest.approx(10.0)

    def test_non_numeric_dwell_skipped(self, repo):
        repo.add(_event(dwell="not-a-number"))
        repo.add(_event(dwell=10.0))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.considered_events == 2
        assert report.sample_count == 1

    def test_boolean_dwell_skipped(self, repo):
        repo.add(_event(dwell=True))
        repo.add(_event(dwell=5.0))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.sample_count == 1
        assert report.total_seconds == pytest.approx(5.0)

    def test_negative_dwell_skipped(self, repo):
        repo.add(_event(dwell=-3.0))
        repo.add(_event(dwell=7.0))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.sample_count == 1
        assert report.minimum_seconds == pytest.approx(7.0)

    def test_integer_dwell_accepted(self, repo):
        repo.add(_event(dwell=8))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.total_seconds == pytest.approx(8.0)

    def test_zero_dwell_accepted(self, repo):
        repo.add(_event(dwell=0))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.sample_count == 1
        assert report.minimum_seconds == 0.0


# ──────────────────────────────────────────────────────────────
# Per-source statistics
# ──────────────────────────────────────────────────────────────
class TestPerSource:
    def test_per_source_split(self, repo):
        repo.add(_event(dwell=10.0, source="indoor_a"))
        repo.add(_event(dwell=20.0, source="indoor_a"))
        repo.add(_event(dwell=40.0, source="indoor_b"))
        report = EventDwellTimeAnalytics(repo).dwell_time()

        assert len(report.per_source) == 2
        a = report.source("indoor_a")
        b = report.source("indoor_b")
        assert a is not None and b is not None
        assert a.sample_count == 2
        assert a.average_seconds == pytest.approx(15.0)
        assert b.sample_count == 1
        assert b.average_seconds == pytest.approx(40.0)

    def test_per_source_sorted_by_name(self, repo):
        repo.add(_event(dwell=1.0, source="zulu"))
        repo.add(_event(dwell=2.0, source="alpha"))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert [s.source for s in report.per_source] == ["alpha", "zulu"]

    def test_per_source_totals_reconcile(self, repo):
        repo.add(_event(dwell=10.0, source="a"))
        repo.add(_event(dwell=20.0, source="b"))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        summed = sum(s.total_seconds for s in report.per_source)
        assert summed == pytest.approx(report.total_seconds)


# ──────────────────────────────────────────────────────────────
# Query translation (window / source / type / stream usage)
# ──────────────────────────────────────────────────────────────
class TestQueryTranslation:
    def test_forwards_time_window(self, repo):
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        EventDwellTimeAnalytics(repo).dwell_time(window)
        assert len(repo.stream_queries) == 1
        q = repo.stream_queries[0]
        assert q.time_from == window.time_from
        assert q.time_to == window.time_to

    def test_forwards_sources(self, repo):
        window = AnalyticsWindow(sources=("indoor_camera",))
        EventDwellTimeAnalytics(repo).dwell_time(window)
        assert repo.stream_queries[0].sources == ("indoor_camera",)

    def test_forwards_event_types(self, repo):
        EventDwellTimeAnalytics(repo).dwell_time(event_types=("purchase",))
        assert repo.stream_queries[0].event_types == ("purchase",)

    def test_time_window_actually_filters(self, repo):
        repo.add(_event(dwell=10.0, timestamp=BASE_TS))
        repo.add(_event(dwell=99.0, timestamp=BASE_TS + timedelta(hours=2)))
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        report = EventDwellTimeAnalytics(repo).dwell_time(window)
        assert report.sample_count == 1
        assert report.maximum_seconds == pytest.approx(10.0)

    def test_source_filter_actually_filters(self, repo):
        repo.add(_event(dwell=10.0, source="a"))
        repo.add(_event(dwell=99.0, source="b"))
        report = EventDwellTimeAnalytics(repo).dwell_time(
            AnalyticsWindow(sources=("a",))
        )
        assert report.sample_count == 1
        assert report.maximum_seconds == pytest.approx(10.0)

    def test_event_type_filter_actually_filters(self, repo):
        repo.add(_event(dwell=10.0, event_type="purchase"))
        repo.add(_event(dwell=99.0, event_type="entry"))
        report = EventDwellTimeAnalytics(repo).dwell_time(
            event_types=("purchase",)
        )
        assert report.sample_count == 1
        assert report.maximum_seconds == pytest.approx(10.0)

    def test_none_window_considers_all(self, repo):
        repo.add(_event(dwell=10.0))
        report = EventDwellTimeAnalytics(repo).dwell_time(None)
        assert report.window == AnalyticsWindow()
        assert report.sample_count == 1


# ──────────────────────────────────────────────────────────────
# Injectable dwell key
# ──────────────────────────────────────────────────────────────
class TestInjectableKey:
    def test_custom_dwell_key(self, repo):
        repo.add(_event(dwell=15.0, dwell_key="lingered_seconds"))
        analytics = EventDwellTimeAnalytics(repo, dwell_key="lingered_seconds")
        report = analytics.dwell_time()
        assert report.sample_count == 1
        assert report.average_seconds == pytest.approx(15.0)

    def test_default_key_is_cashier_seconds(self, repo):
        repo.add(_event(dwell=9.0, dwell_key="cashier_seconds"))
        report = EventDwellTimeAnalytics(repo).dwell_time()
        assert report.sample_count == 1

    def test_rejects_empty_dwell_key(self, repo):
        with pytest.raises(ValueError):
            EventDwellTimeAnalytics(repo, dwell_key="")


# ──────────────────────────────────────────────────────────────
# Input validation
# ──────────────────────────────────────────────────────────────
class TestInputValidation:
    def test_rejects_out_of_range_percentile(self, repo):
        with pytest.raises(ValueError):
            EventDwellTimeAnalytics(repo).dwell_time(percentiles=[101.0])

    def test_rejects_negative_percentile(self, repo):
        with pytest.raises(ValueError):
            EventDwellTimeAnalytics(repo).dwell_time(percentiles=[-1.0])

    def test_rejects_non_numeric_percentile(self, repo):
        with pytest.raises(ValueError):
            EventDwellTimeAnalytics(repo).dwell_time(
                percentiles=["nope"]  # type: ignore[list-item]
            )

    def test_rejects_boolean_percentile(self, repo):
        with pytest.raises(ValueError):
            EventDwellTimeAnalytics(repo).dwell_time(percentiles=[True])

    def test_rejects_empty_event_type(self, repo):
        with pytest.raises(ValueError):
            EventDwellTimeAnalytics(repo).dwell_time(event_types=[""])

    def test_empty_percentiles_allowed(self, repo):
        repo.add(_event(dwell=5.0))
        report = EventDwellTimeAnalytics(repo).dwell_time(percentiles=[])
        assert report.percentiles == ()


# ──────────────────────────────────────────────────────────────
# Error translation (§16-style boundary translation)
# ──────────────────────────────────────────────────────────────
class TestErrorTranslation:
    def test_storage_error_becomes_data_access_error(self, repo):
        repo.fail = ReadError("db exploded")
        with pytest.raises(DataAccessError):
            EventDwellTimeAnalytics(repo).dwell_time()

    def test_data_access_error_is_an_analytics_error(self, repo):
        repo.fail = ReadError("db exploded")
        with pytest.raises(AnalyticsError):
            EventDwellTimeAnalytics(repo).dwell_time()

    def test_original_storage_error_preserved_as_cause(self, repo):
        original = ReadError("db exploded")
        repo.fail = original
        try:
            EventDwellTimeAnalytics(repo).dwell_time()
        except DataAccessError as exc:
            assert exc.__cause__ is original
        else:  # pragma: no cover - the call must raise
            pytest.fail("expected DataAccessError")


# ──────────────────────────────────────────────────────────────
# Factory / façade composition
# ──────────────────────────────────────────────────────────────
class TestComposition:
    def test_build_returns_the_abstraction(self, repo):
        analytics = build_dwell_time_analytics(repo)
        assert isinstance(analytics, DwellTimeAnalytics)

    def test_build_passes_custom_key(self, repo):
        repo.add(_event(dwell=3.0, dwell_key="foo"))
        analytics = build_dwell_time_analytics(repo, dwell_key="foo")
        assert analytics.dwell_time().sample_count == 1

    def test_engine_exposes_dwell_time_abstraction(self, repo):
        engine = AnalyticsEngine(repo)
        assert isinstance(engine.dwell_time, DwellTimeAnalytics)

    def test_engine_dwell_time_works(self, repo):
        repo.add(_event(dwell=10.0))
        repo.add(_event(dwell=30.0))
        engine = AnalyticsEngine(repo)
        assert engine.dwell_time.dwell_time().average_seconds == pytest.approx(
            20.0
        )

    def test_engine_accepts_injected_dwell_time(self, repo):
        sentinel = EventDwellTimeAnalytics(repo)
        engine = AnalyticsEngine(repo, dwell_time=sentinel)
        assert engine.dwell_time is sentinel


# ──────────────────────────────────────────────────────────────
# Read-only guarantee
# ──────────────────────────────────────────────────────────────
class TestReadOnly:
    def test_dwell_time_does_not_write(self, repo):
        repo.add(_event(dwell=10.0))
        before = len(repo._events)
        EventDwellTimeAnalytics(repo).dwell_time()
        assert len(repo._events) == before

    def test_missing_event_lookup_untouched(self, repo):
        assert repo.get(uuid4()) is None
