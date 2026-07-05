"""
tests/analytics/test_zone_analytics.py
---------------------------------------
Unit tests for the Analytics Engine's fourth milestone: zone analytics
(PLATFORM_ARCHITECTURE §1.4; IMPLEMENTATION_PLAN_V2 Milestone 4).

Layered like the conversion / heatmap / dwell-time suites:

* **Value objects** — ``SourceZoneStatistics``, ``ZoneStatistics`` and
  ``ZoneReport`` contracts (defaults, immutability, validation, derived
  helpers).
* **Port structure** — ``ZoneAnalytics`` is abstract with the declared method
  surface; incomplete subclasses cannot be instantiated.
* **Behavioral contract** — ``EventZoneAnalytics`` over a fake
  ``EventRepository``: correct per-zone event / visitor / purchase counts,
  utilization shares, per-source breakdown, empty-dataset edge case, graceful
  skipping of events without a zone, injectable keys / purchase type,
  window/source/type forwarding into the query, and storage-error translation
  to ``DataAccessError``.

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
    EventZoneAnalytics,
    SourceZoneStatistics,
    ZoneAnalytics,
    ZoneReport,
    ZoneStatistics,
    build_zone_analytics,
)
from analytics.factory import AnalyticsEngine
from event import Event
from event_bus import EventBus
from storage.ports.errors import ReadError, StorageError
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import EventQuery, Page

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)
ZONE_KEY = "zone"
VISITOR_KEY = "track_id"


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
    zone: Any = None,
    zone_key: str = ZONE_KEY,
    visitor: Any = None,
    visitor_key: str = VISITOR_KEY,
    event_type: str = "entry",
    source: str = "cam",
    timestamp: Optional[datetime] = None,
) -> Event:
    payload: dict[str, Any] = {}
    if zone is not None:
        payload[zone_key] = zone
    if visitor is not None:
        payload[visitor_key] = visitor
    kwargs: dict[str, Any] = {"payload": payload}
    if timestamp is not None:
        kwargs["timestamp"] = timestamp
    return Event(event_type=event_type, source=source, **kwargs)


@pytest.fixture
def repo() -> _FakeRepository:
    return _FakeRepository()


# ──────────────────────────────────────────────────────────────
# SourceZoneStatistics value object
# ──────────────────────────────────────────────────────────────
class TestSourceZoneStatistics:
    def test_holds_values(self):
        s = SourceZoneStatistics(
            source="cam",
            event_count=5,
            visitor_count=3,
            purchase_count=2,
        )
        assert s.source == "cam"
        assert s.event_count == 5
        assert s.visitor_count == 3
        assert s.purchase_count == 2

    def test_is_immutable(self):
        s = SourceZoneStatistics(
            source="cam", event_count=1, visitor_count=1, purchase_count=0
        )
        with pytest.raises(Exception):
            s.event_count = 2  # type: ignore[misc]

    def test_is_hashable(self):
        s = SourceZoneStatistics(
            source="cam", event_count=1, visitor_count=1, purchase_count=0
        )
        assert hash(s) is not None

    def test_rejects_empty_source(self):
        with pytest.raises(ValueError):
            SourceZoneStatistics(
                source="", event_count=1, visitor_count=0, purchase_count=0
            )

    def test_rejects_negative_count(self):
        with pytest.raises(ValueError):
            SourceZoneStatistics(
                source="cam",
                event_count=-1,
                visitor_count=0,
                purchase_count=0,
            )

    def test_rejects_visitors_exceeding_events(self):
        with pytest.raises(ValueError):
            SourceZoneStatistics(
                source="cam",
                event_count=1,
                visitor_count=2,
                purchase_count=0,
            )

    def test_rejects_purchases_exceeding_events(self):
        with pytest.raises(ValueError):
            SourceZoneStatistics(
                source="cam",
                event_count=1,
                visitor_count=0,
                purchase_count=2,
            )


# ──────────────────────────────────────────────────────────────
# ZoneStatistics value object
# ──────────────────────────────────────────────────────────────
class TestZoneStatistics:
    def _stats(self, **overrides: Any) -> ZoneStatistics:
        base: dict[str, Any] = dict(
            zone="entrance",
            event_count=4,
            visitor_count=3,
            purchase_count=1,
            utilization=1.0,
            per_source=(
                SourceZoneStatistics(
                    source="cam",
                    event_count=4,
                    visitor_count=3,
                    purchase_count=1,
                ),
            ),
        )
        base.update(overrides)
        return ZoneStatistics(**base)

    def test_holds_values(self):
        z = self._stats()
        assert z.zone == "entrance"
        assert z.event_count == 4
        assert z.utilization == 1.0

    def test_utilization_percentage(self):
        z = self._stats(utilization=0.25)
        assert z.utilization_percentage == pytest.approx(25.0)

    def test_source_lookup(self):
        z = self._stats()
        assert z.source("cam") is not None
        assert z.source("absent") is None

    def test_is_immutable(self):
        z = self._stats()
        with pytest.raises(Exception):
            z.event_count = 9  # type: ignore[misc]

    def test_is_hashable(self):
        assert hash(self._stats()) is not None

    def test_rejects_empty_zone(self):
        with pytest.raises(ValueError):
            self._stats(zone="")

    def test_rejects_visitors_exceeding_events(self):
        with pytest.raises(ValueError):
            self._stats(visitor_count=5)

    def test_rejects_utilization_out_of_range(self):
        with pytest.raises(ValueError):
            self._stats(utilization=1.5)

    def test_rejects_per_source_event_mismatch(self):
        bad = SourceZoneStatistics(
            source="cam", event_count=2, visitor_count=1, purchase_count=1
        )
        with pytest.raises(ValueError):
            self._stats(per_source=(bad,))

    def test_rejects_per_source_purchase_mismatch(self):
        bad = SourceZoneStatistics(
            source="cam", event_count=4, visitor_count=3, purchase_count=0
        )
        with pytest.raises(ValueError):
            self._stats(purchase_count=1, per_source=(bad,))

    def test_rejects_duplicate_sources(self):
        one = SourceZoneStatistics(
            source="cam", event_count=2, visitor_count=1, purchase_count=0
        )
        two = SourceZoneStatistics(
            source="cam", event_count=2, visitor_count=2, purchase_count=1
        )
        with pytest.raises(ValueError):
            self._stats(per_source=(one, two))

    def test_rejects_per_source_visitors_below_zone(self):
        # Zone claims 3 distinct visitors but sources only saw 1 in total —
        # impossible (union <= sum of parts).
        src = SourceZoneStatistics(
            source="cam", event_count=4, visitor_count=1, purchase_count=1
        )
        with pytest.raises(ValueError):
            self._stats(visitor_count=3, per_source=(src,))


# ──────────────────────────────────────────────────────────────
# ZoneReport value object
# ──────────────────────────────────────────────────────────────
class TestZoneReport:
    def _zone(self, name: str, events: int, util: float) -> ZoneStatistics:
        return ZoneStatistics(
            zone=name,
            event_count=events,
            visitor_count=0,
            purchase_count=0,
            utilization=util,
            per_source=(
                SourceZoneStatistics(
                    source="cam",
                    event_count=events,
                    visitor_count=0,
                    purchase_count=0,
                ),
            ),
        )

    def _report(self, **overrides: Any) -> ZoneReport:
        base: dict[str, Any] = dict(
            window=AnalyticsWindow(),
            considered_events=10,
            zoned_events=10,
            zones=(
                self._zone("a", 6, 0.6),
                self._zone("b", 4, 0.4),
            ),
        )
        base.update(overrides)
        return ZoneReport(**base)

    def test_holds_values(self):
        report = self._report()
        assert report.zoned_events == 10
        assert report.is_empty is False
        assert report.zone_names == ("a", "b")

    def test_zone_lookup(self):
        report = self._report()
        assert report.zone("a") is not None
        assert report.zone("absent") is None

    def test_busiest_zone(self):
        report = self._report()
        busiest = report.busiest_zone
        assert busiest is not None
        assert busiest.zone == "a"

    def test_is_immutable(self):
        report = self._report()
        with pytest.raises(Exception):
            report.zoned_events = 5  # type: ignore[misc]

    def test_is_hashable(self):
        assert hash(self._report()) is not None

    def test_rejects_zoned_exceeding_considered(self):
        with pytest.raises(ValueError):
            self._report(considered_events=5, zoned_events=10)

    def test_rejects_duplicate_zone(self):
        with pytest.raises(ValueError):
            self._report(
                zones=(self._zone("a", 5, 0.5), self._zone("a", 5, 0.5))
            )

    def test_rejects_event_sum_mismatch(self):
        with pytest.raises(ValueError):
            self._report(
                zoned_events=10,
                zones=(self._zone("a", 6, 0.6), self._zone("b", 3, 0.3)),
            )

    def test_rejects_inconsistent_utilization(self):
        with pytest.raises(ValueError):
            self._report(
                zones=(self._zone("a", 6, 0.9), self._zone("b", 4, 0.4))
            )

    def test_rejects_zero_event_zone(self):
        with pytest.raises(ValueError):
            ZoneReport(
                window=AnalyticsWindow(),
                considered_events=0,
                zoned_events=0,
                zones=(self._zone("a", 0, 0.0),),
            )

    def test_empty_report_valid(self):
        report = ZoneReport(
            window=AnalyticsWindow(),
            considered_events=0,
            zoned_events=0,
            zones=(),
        )
        assert report.is_empty is True
        assert report.busiest_zone is None
        assert report.zone_names == ()

    def test_rejects_nonempty_zones_when_zero(self):
        with pytest.raises(ValueError):
            ZoneReport(
                window=AnalyticsWindow(),
                considered_events=5,
                zoned_events=0,
                zones=(self._zone("a", 1, 1.0),),
            )


# ──────────────────────────────────────────────────────────────
# Port structure
# ──────────────────────────────────────────────────────────────
class TestPortStructure:
    def test_port_is_abstract(self):
        with pytest.raises(TypeError):
            ZoneAnalytics()  # type: ignore[abstract]

    def test_declares_method_surface(self):
        assert "zone_report" in ZoneAnalytics.__abstractmethods__

    def test_incomplete_subclass_cannot_instantiate(self):
        class Partial(ZoneAnalytics):
            pass

        with pytest.raises(TypeError):
            Partial()  # type: ignore[abstract]

    def test_signature_defaults(self):
        sig = inspect.signature(ZoneAnalytics.zone_report)
        assert sig.parameters["window"].default is None
        assert sig.parameters["event_types"].default is None

    def test_implementation_is_a_zone_analytics(self, repo):
        assert isinstance(EventZoneAnalytics(repo), ZoneAnalytics)


# ──────────────────────────────────────────────────────────────
# Zone computation
# ──────────────────────────────────────────────────────────────
class TestZoneComputation:
    def test_basic_counts(self, repo):
        repo.add(_event(zone="entrance", visitor=1))
        repo.add(_event(zone="entrance", visitor=2))
        repo.add(_event(zone="cashier", visitor=3))
        report = EventZoneAnalytics(repo).zone_report()

        assert report.considered_events == 3
        assert report.zoned_events == 3
        entrance = report.zone("entrance")
        cashier = report.zone("cashier")
        assert entrance is not None and cashier is not None
        assert entrance.event_count == 2
        assert cashier.event_count == 1

    def test_visitor_counts_are_distinct(self, repo):
        # Same visitor seen twice in one zone counts once.
        repo.add(_event(zone="entrance", visitor=7))
        repo.add(_event(zone="entrance", visitor=7))
        repo.add(_event(zone="entrance", visitor=8))
        report = EventZoneAnalytics(repo).zone_report()
        entrance = report.zone("entrance")
        assert entrance is not None
        assert entrance.event_count == 3
        assert entrance.visitor_count == 2

    def test_purchase_counts(self, repo):
        repo.add(_event(zone="cashier", visitor=1, event_type="purchase"))
        repo.add(_event(zone="cashier", visitor=2, event_type="purchase"))
        repo.add(_event(zone="cashier", visitor=3, event_type="entry"))
        report = EventZoneAnalytics(repo).zone_report()
        cashier = report.zone("cashier")
        assert cashier is not None
        assert cashier.purchase_count == 2
        assert cashier.event_count == 3

    def test_utilization_shares(self, repo):
        for _ in range(3):
            repo.add(_event(zone="a", visitor=1))
        repo.add(_event(zone="b", visitor=2))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        b = report.zone("b")
        assert a is not None and b is not None
        assert a.utilization == pytest.approx(0.75)
        assert b.utilization == pytest.approx(0.25)
        assert a.utilization_percentage == pytest.approx(75.0)

    def test_utilization_sums_to_one(self, repo):
        repo.add(_event(zone="a", visitor=1))
        repo.add(_event(zone="b", visitor=2))
        repo.add(_event(zone="c", visitor=3))
        report = EventZoneAnalytics(repo).zone_report()
        assert sum(z.utilization for z in report.zones) == pytest.approx(1.0)

    def test_zones_sorted_by_name(self, repo):
        repo.add(_event(zone="zulu", visitor=1))
        repo.add(_event(zone="alpha", visitor=2))
        report = EventZoneAnalytics(repo).zone_report()
        assert report.zone_names == ("alpha", "zulu")


# ──────────────────────────────────────────────────────────────
# Per-source breakdown
# ──────────────────────────────────────────────────────────────
class TestPerSource:
    def test_per_source_split(self, repo):
        repo.add(_event(zone="a", visitor=1, source="cam_x"))
        repo.add(_event(zone="a", visitor=2, source="cam_x"))
        repo.add(_event(zone="a", visitor=3, source="cam_y"))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        assert len(a.per_source) == 2
        x = a.source("cam_x")
        y = a.source("cam_y")
        assert x is not None and y is not None
        assert x.event_count == 2
        assert y.event_count == 1

    def test_per_source_sorted_by_name(self, repo):
        repo.add(_event(zone="a", visitor=1, source="zulu"))
        repo.add(_event(zone="a", visitor=2, source="alpha"))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        assert [s.source for s in a.per_source] == ["alpha", "zulu"]

    def test_per_source_events_reconcile(self, repo):
        repo.add(_event(zone="a", visitor=1, source="x"))
        repo.add(_event(zone="a", visitor=2, source="y"))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        assert sum(s.event_count for s in a.per_source) == a.event_count

    def test_same_visitor_across_sources(self, repo):
        # One visitor seen from two sources: 1 distinct for the zone, but 1 per
        # source, so per-source visitor counts over-count (allowed).
        repo.add(_event(zone="a", visitor=5, source="x"))
        repo.add(_event(zone="a", visitor=5, source="y"))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        assert a.visitor_count == 1
        assert sum(s.visitor_count for s in a.per_source) == 2


# ──────────────────────────────────────────────────────────────
# Edge cases / graceful extraction
# ──────────────────────────────────────────────────────────────
class TestEdgeCases:
    def test_empty_dataset_is_empty_not_error(self, repo):
        report = EventZoneAnalytics(repo).zone_report()
        assert report.is_empty is True
        assert report.zoned_events == 0
        assert report.zones == ()

    def test_events_without_zone_considered_not_counted(self, repo):
        repo.add(_event(zone="a", visitor=1))
        repo.add(_event(zone=None, visitor=2))  # no zone field
        report = EventZoneAnalytics(repo).zone_report()
        assert report.considered_events == 2
        assert report.zoned_events == 1

    def test_empty_string_zone_skipped(self, repo):
        repo.add(_event(zone="", visitor=1))
        repo.add(_event(zone="a", visitor=2))
        report = EventZoneAnalytics(repo).zone_report()
        assert report.zoned_events == 1
        assert report.zone_names == ("a",)

    def test_boolean_zone_skipped(self, repo):
        repo.add(_event(zone=True, visitor=1))
        repo.add(_event(zone="a", visitor=2))
        report = EventZoneAnalytics(repo).zone_report()
        assert report.zoned_events == 1

    def test_integer_zone_accepted(self, repo):
        repo.add(_event(zone=3, visitor=1))
        report = EventZoneAnalytics(repo).zone_report()
        assert report.zone_names == ("3",)

    def test_events_without_visitor_still_counted(self, repo):
        repo.add(_event(zone="a", visitor=None))
        repo.add(_event(zone="a", visitor=None))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        assert a.event_count == 2
        assert a.visitor_count == 0

    def test_string_visitor_identity(self, repo):
        repo.add(_event(zone="a", visitor="person-1"))
        repo.add(_event(zone="a", visitor="person-1"))
        repo.add(_event(zone="a", visitor="person-2"))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        assert a.visitor_count == 2

    def test_boolean_visitor_skipped(self, repo):
        repo.add(_event(zone="a", visitor=True))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        assert a.event_count == 1
        assert a.visitor_count == 0


# ──────────────────────────────────────────────────────────────
# Query translation (window / source / type / stream usage)
# ──────────────────────────────────────────────────────────────
class TestQueryTranslation:
    def test_forwards_time_window(self, repo):
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        EventZoneAnalytics(repo).zone_report(window)
        assert len(repo.stream_queries) == 1
        q = repo.stream_queries[0]
        assert q.time_from == window.time_from
        assert q.time_to == window.time_to

    def test_forwards_sources(self, repo):
        window = AnalyticsWindow(sources=("indoor_camera",))
        EventZoneAnalytics(repo).zone_report(window)
        assert repo.stream_queries[0].sources == ("indoor_camera",)

    def test_forwards_event_types(self, repo):
        EventZoneAnalytics(repo).zone_report(event_types=("purchase",))
        assert repo.stream_queries[0].event_types == ("purchase",)

    def test_time_window_actually_filters(self, repo):
        repo.add(_event(zone="a", visitor=1, timestamp=BASE_TS))
        repo.add(
            _event(
                zone="b", visitor=2, timestamp=BASE_TS + timedelta(hours=2)
            )
        )
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        report = EventZoneAnalytics(repo).zone_report(window)
        assert report.zone_names == ("a",)

    def test_source_filter_actually_filters(self, repo):
        repo.add(_event(zone="a", visitor=1, source="x"))
        repo.add(_event(zone="b", visitor=2, source="y"))
        report = EventZoneAnalytics(repo).zone_report(
            AnalyticsWindow(sources=("x",))
        )
        assert report.zone_names == ("a",)

    def test_event_type_filter_actually_filters(self, repo):
        repo.add(_event(zone="a", visitor=1, event_type="purchase"))
        repo.add(_event(zone="b", visitor=2, event_type="entry"))
        report = EventZoneAnalytics(repo).zone_report(
            event_types=("purchase",)
        )
        assert report.zone_names == ("a",)

    def test_none_window_considers_all(self, repo):
        repo.add(_event(zone="a", visitor=1))
        report = EventZoneAnalytics(repo).zone_report(None)
        assert report.window == AnalyticsWindow()
        assert report.zoned_events == 1


# ──────────────────────────────────────────────────────────────
# Injectable keys / purchase type
# ──────────────────────────────────────────────────────────────
class TestInjectableConfig:
    def test_custom_zone_key(self, repo):
        repo.add(_event(zone="a", zone_key="area", visitor=1))
        analytics = EventZoneAnalytics(repo, zone_key="area")
        report = analytics.zone_report()
        assert report.zone_names == ("a",)

    def test_custom_visitor_key(self, repo):
        repo.add(_event(zone="a", visitor=1, visitor_key="pid"))
        repo.add(_event(zone="a", visitor=1, visitor_key="pid"))
        analytics = EventZoneAnalytics(repo, visitor_key="pid")
        report = analytics.zone_report()
        a = report.zone("a")
        assert a is not None
        assert a.visitor_count == 1

    def test_custom_purchase_type(self, repo):
        repo.add(_event(zone="a", visitor=1, event_type="bought"))
        analytics = EventZoneAnalytics(repo, purchase_type="bought")
        report = analytics.zone_report()
        a = report.zone("a")
        assert a is not None
        assert a.purchase_count == 1

    def test_default_purchase_type_is_purchase(self, repo):
        repo.add(_event(zone="a", visitor=1, event_type="purchase"))
        report = EventZoneAnalytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        assert a.purchase_count == 1

    def test_rejects_empty_zone_key(self, repo):
        with pytest.raises(ValueError):
            EventZoneAnalytics(repo, zone_key="")

    def test_rejects_empty_visitor_key(self, repo):
        with pytest.raises(ValueError):
            EventZoneAnalytics(repo, visitor_key="")

    def test_rejects_empty_purchase_type(self, repo):
        with pytest.raises(ValueError):
            EventZoneAnalytics(repo, purchase_type="")


# ──────────────────────────────────────────────────────────────
# Input validation
# ──────────────────────────────────────────────────────────────
class TestInputValidation:
    def test_rejects_empty_event_type(self, repo):
        with pytest.raises(ValueError):
            EventZoneAnalytics(repo).zone_report(event_types=[""])


# ──────────────────────────────────────────────────────────────
# Error translation (§16-style boundary translation)
# ──────────────────────────────────────────────────────────────
class TestErrorTranslation:
    def test_storage_error_becomes_data_access_error(self, repo):
        repo.fail = ReadError("db exploded")
        with pytest.raises(DataAccessError):
            EventZoneAnalytics(repo).zone_report()

    def test_data_access_error_is_an_analytics_error(self, repo):
        repo.fail = ReadError("db exploded")
        with pytest.raises(AnalyticsError):
            EventZoneAnalytics(repo).zone_report()

    def test_original_storage_error_preserved_as_cause(self, repo):
        original = ReadError("db exploded")
        repo.fail = original
        try:
            EventZoneAnalytics(repo).zone_report()
        except DataAccessError as exc:
            assert exc.__cause__ is original
        else:  # pragma: no cover - the call must raise
            pytest.fail("expected DataAccessError")


# ──────────────────────────────────────────────────────────────
# Factory / façade composition
# ──────────────────────────────────────────────────────────────
class TestComposition:
    def test_build_returns_the_abstraction(self, repo):
        analytics = build_zone_analytics(repo)
        assert isinstance(analytics, ZoneAnalytics)

    def test_build_passes_custom_keys(self, repo):
        repo.add(_event(zone="a", zone_key="area", visitor=1))
        analytics = build_zone_analytics(repo, zone_key="area")
        assert analytics.zone_report().zone_names == ("a",)

    def test_engine_exposes_zone_abstraction(self, repo):
        engine = AnalyticsEngine(repo)
        assert isinstance(engine.zone, ZoneAnalytics)

    def test_engine_zone_works(self, repo):
        repo.add(_event(zone="a", visitor=1))
        repo.add(_event(zone="a", visitor=2))
        engine = AnalyticsEngine(repo)
        a = engine.zone.zone_report().zone("a")
        assert a is not None
        assert a.event_count == 2

    def test_engine_accepts_injected_zone(self, repo):
        sentinel = EventZoneAnalytics(repo)
        engine = AnalyticsEngine(repo, zone=sentinel)
        assert engine.zone is sentinel


# ──────────────────────────────────────────────────────────────
# Read-only guarantee
# ──────────────────────────────────────────────────────────────
class TestReadOnly:
    def test_zone_report_does_not_write(self, repo):
        repo.add(_event(zone="a", visitor=1))
        before = len(repo._events)
        EventZoneAnalytics(repo).zone_report()
        assert len(repo._events) == before

    def test_missing_event_lookup_untouched(self, repo):
        assert repo.get(uuid4()) is None
