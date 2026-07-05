"""
tests/analytics/test_zone_integration.py
------------------------------------------
Integration tests for the zone milestone against a *real*
``SQLiteEventRepository`` (no mocks): the zone engine reads persisted events
through the ``EventRepository`` abstraction end to end.

These prove the composition-root scenario the design intends (STORAGE §7,
§24.9): events are persisted by the Storage System, and the Analytics Engine
summarises per-zone activity over them purely by reading through the repository,
with no knowledge of SQLite. Covered:

* per-zone event / visitor / purchase counts and utilization over a real store
  (in-memory and temp-file, surviving a reopen);
* empty-store edge case → empty report (Milestone 4 acceptance criterion);
* per-source breakdown and graceful skipping of events that carry no zone;
* time-window, source, and event-type filtering pushed down to the repository;
* concrete CV events (``PurchaseEvent`` / ``EntryEvent`` carrying a ``zone``
  payload field) when the domain module is importable;
* the ``build_zone_analytics`` helper and ``AnalyticsEngine`` façade over a
  factory-built repository.

Isolation: in-memory / temp-file SQLite; deterministic and CI-friendly.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from analytics import (
    AnalyticsEngine,
    AnalyticsWindow,
    build_zone_analytics,
)
from event import Event
from storage import EventQuery, SQLiteEventRepository, StorageConfig, StorageFactory

try:
    from event_types import EntryEvent, PurchaseEvent

    EVENT_TYPES_AVAILABLE = True
except Exception:  # noqa: BLE001
    EVENT_TYPES_AVAILABLE = False

requires_cv_events = pytest.mark.skipif(
    not EVENT_TYPES_AVAILABLE,
    reason="event_types (concrete CV events) not importable in this environment",
)

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)
ZONE_KEY = "zone"
VISITOR_KEY = "track_id"


def _event(
    *,
    zone: Any = None,
    visitor: Any = None,
    event_type: str = "visit",
    source: str = "cam",
    timestamp: datetime | None = None,
) -> Event:
    payload: dict[str, Any] = {}
    if zone is not None:
        payload[ZONE_KEY] = zone
    if visitor is not None:
        payload[VISITOR_KEY] = visitor
    kwargs: dict[str, Any] = {"payload": payload}
    if timestamp is not None:
        kwargs["timestamp"] = timestamp
    return Event(event_type=event_type, source=source, **kwargs)


@pytest.fixture
def repo():
    repository = SQLiteEventRepository(":memory:")
    try:
        yield repository
    finally:
        repository.close()


# ──────────────────────────────────────────────────────────────
# Zone analytics over a real SQLite repository
# ──────────────────────────────────────────────────────────────
class TestZoneOverSQLite:
    def test_basic_counts_end_to_end(self, repo):
        repo.save_many(
            [
                _event(zone="entrance", visitor=1),
                _event(zone="entrance", visitor=2),
                _event(zone="cashier", visitor=3),
            ]
        )
        report = build_zone_analytics(repo).zone_report()
        assert report.considered_events == 3
        assert report.zoned_events == 3
        entrance = report.zone("entrance")
        cashier = report.zone("cashier")
        assert entrance is not None and cashier is not None
        assert entrance.event_count == 2
        assert entrance.visitor_count == 2
        assert cashier.event_count == 1

    def test_empty_store_is_empty(self, repo):
        report = build_zone_analytics(repo).zone_report()
        assert report.is_empty is True
        assert report.zoned_events == 0
        assert report.zones == ()

    def test_distinct_visitors_and_utilization(self, repo):
        repo.save_many(
            [
                _event(zone="a", visitor=1),
                _event(zone="a", visitor=1),
                _event(zone="a", visitor=2),
                _event(zone="b", visitor=3),
            ]
        )
        report = build_zone_analytics(repo).zone_report()
        a = report.zone("a")
        b = report.zone("b")
        assert a is not None and b is not None
        assert a.event_count == 3
        assert a.visitor_count == 2
        assert a.utilization == pytest.approx(0.75)
        assert b.utilization == pytest.approx(0.25)

    def test_purchase_counts(self, repo):
        repo.save_many(
            [
                _event(zone="cashier", visitor=1, event_type="checkout"),
                _event(zone="cashier", visitor=2, event_type="checkout"),
                _event(zone="cashier", visitor=3, event_type="visit"),
            ]
        )
        report = build_zone_analytics(
            repo, purchase_type="checkout"
        ).zone_report()
        cashier = report.zone("cashier")
        assert cashier is not None
        assert cashier.purchase_count == 2
        assert cashier.event_count == 3

    def test_events_without_zone_skipped(self, repo):
        repo.save(_event(zone="a", visitor=1))
        repo.save(_event(zone=None, visitor=2))
        report = build_zone_analytics(repo).zone_report()
        assert report.considered_events == 2
        assert report.zoned_events == 1

    def test_per_source_breakdown(self, repo):
        repo.save(_event(zone="a", visitor=1, source="cam_x"))
        repo.save(_event(zone="a", visitor=2, source="cam_x"))
        repo.save(_event(zone="a", visitor=3, source="cam_y"))
        report = build_zone_analytics(repo).zone_report()
        a = report.zone("a")
        assert a is not None
        x = a.source("cam_x")
        y = a.source("cam_y")
        assert x is not None and y is not None
        assert x.event_count == 2
        assert y.event_count == 1

    def test_time_window_filtering(self, repo):
        repo.save(_event(zone="a", visitor=1, timestamp=BASE_TS))
        repo.save(
            _event(
                zone="b", visitor=2, timestamp=BASE_TS + timedelta(hours=3)
            )
        )
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        report = build_zone_analytics(repo).zone_report(window)
        assert report.zone_names == ("a",)

    def test_source_filtering(self, repo):
        repo.save(_event(zone="a", visitor=1, source="x"))
        repo.save(_event(zone="b", visitor=2, source="y"))
        report = build_zone_analytics(repo).zone_report(
            AnalyticsWindow(sources=("x",))
        )
        assert report.zone_names == ("a",)

    def test_event_type_filtering(self, repo):
        repo.save(_event(zone="a", visitor=1, event_type="visit"))
        repo.save(_event(zone="b", visitor=2, event_type="browse"))
        report = build_zone_analytics(repo).zone_report(
            event_types=("visit",)
        )
        assert report.zone_names == ("a",)

    def test_persists_across_reopen(self, tmp_path):
        path = str(tmp_path / "events.db")
        first = SQLiteEventRepository(path)
        first.save_many(
            [_event(zone="a", visitor=1), _event(zone="a", visitor=2)]
        )
        first.close()

        second = SQLiteEventRepository(path)
        try:
            report = build_zone_analytics(second).zone_report()
            a = report.zone("a")
            assert a is not None
            assert a.event_count == 2
            assert a.visitor_count == 2
        finally:
            second.close()


# ──────────────────────────────────────────────────────────────
# Factory-built repository + AnalyticsEngine façade
# ──────────────────────────────────────────────────────────────
class TestEngineOverFactoryRepository:
    def test_engine_over_factory_repository(self):
        repository = StorageFactory().create(StorageConfig.sqlite(":memory:"))
        try:
            repository.save_many(
                [_event(zone="a", visitor=1), _event(zone="a", visitor=2)]
            )
            engine = AnalyticsEngine(repository)
            a = engine.zone.zone_report().zone("a")
            assert a is not None
            assert a.event_count == 2
        finally:
            repository.close()

    def test_zone_report_does_not_mutate_store(self, repo):
        repo.save_many(
            [_event(zone="a", visitor=1), _event(zone="b", visitor=2)]
        )
        before = repo.count(EventQuery())
        build_zone_analytics(repo).zone_report()
        assert repo.count(EventQuery()) == before


# ──────────────────────────────────────────────────────────────
# Concrete CV events carrying a zone
# ──────────────────────────────────────────────────────────────
@requires_cv_events
class TestZoneWithCvEvents:
    def _payload(self, **extra: Any) -> dict[str, Any]:
        payload = {"track_id": 1, "frame": 1, "time_sec": 1.0}
        payload.update(extra)
        return payload

    def test_cv_events_with_zone(self, repo):
        repo.save(
            EntryEvent(
                source="entrance_camera",
                payload=self._payload(track_id=1, zone="entrance"),
            )
        )
        repo.save(
            PurchaseEvent(
                source="indoor_camera",
                payload=self._payload(
                    track_id=2, zone="cashier", cashier_seconds=8.0
                ),
            )
        )
        report = build_zone_analytics(repo).zone_report()
        assert report.zoned_events == 2
        cashier = report.zone("cashier")
        assert cashier is not None
        assert cashier.purchase_count == 1
        assert cashier.visitor_count == 1

    def test_cv_events_without_zone_are_considered(self, repo):
        # The current CV pipeline does not emit a zone field; such events are
        # considered but contribute to no zone, never raising.
        repo.save(EntryEvent(source="entrance", payload=self._payload()))
        report = build_zone_analytics(repo).zone_report()
        assert report.considered_events == 1
        assert report.is_empty is True
