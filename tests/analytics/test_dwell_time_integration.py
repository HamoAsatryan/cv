"""
tests/analytics/test_dwell_time_integration.py
-----------------------------------------------
Integration tests for the dwell-time milestone against a *real*
``SQLiteEventRepository`` (no mocks): the dwell-time engine reads persisted
events through the ``EventRepository`` abstraction end to end.

These prove the composition-root scenario the design intends (STORAGE §7,
§24.9): events are persisted by the Storage System, and the Analytics Engine
summarises dwell time over them purely by reading through the repository, with
no knowledge of SQLite. Covered:

* aggregation of dwell-time durations over a real store (in-memory and
  temp-file, surviving a reopen);
* empty-store edge case → all-zero report (Milestone 4 acceptance criterion);
* per-source statistics, custom percentiles, and graceful skipping of events
  that carry no dwell value;
* time-window, source, and event-type filtering pushed down to the repository;
* concrete CV events (``PurchaseEvent`` carrying ``cashier_seconds``;
  ``EntryEvent`` carrying none) when the domain module is importable;
* the ``build_dwell_time_analytics`` helper and ``AnalyticsEngine`` façade over
  a factory-built repository.

Isolation: in-memory / temp-file SQLite; deterministic and CI-friendly.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from analytics import (
    AnalyticsEngine,
    AnalyticsWindow,
    build_dwell_time_analytics,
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
DWELL_KEY = "cashier_seconds"


def _event(
    *,
    dwell: Any = None,
    event_type: str = "linger",
    source: str = "cam",
    timestamp: datetime | None = None,
) -> Event:
    payload: dict[str, Any] = {}
    if dwell is not None:
        payload[DWELL_KEY] = dwell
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
# Dwell time over a real SQLite repository
# ──────────────────────────────────────────────────────────────
class TestDwellTimeOverSQLite:
    def test_basic_statistics_end_to_end(self, repo):
        repo.save_many([_event(dwell=v) for v in (10.0, 20.0, 30.0)])
        report = build_dwell_time_analytics(repo).dwell_time()
        assert report.sample_count == 3
        assert report.considered_events == 3
        assert report.average_seconds == pytest.approx(20.0)
        assert report.median_seconds == pytest.approx(20.0)
        assert report.minimum_seconds == pytest.approx(10.0)
        assert report.maximum_seconds == pytest.approx(30.0)

    def test_empty_store_all_zero(self, repo):
        report = build_dwell_time_analytics(repo).dwell_time()
        assert report.is_empty is True
        assert report.sample_count == 0
        assert report.average_seconds == 0.0
        assert report.per_source == ()

    def test_events_without_dwell_skipped(self, repo):
        repo.save(_event(dwell=12.0))
        repo.save(_event(dwell=None, event_type="idle"))
        report = build_dwell_time_analytics(repo).dwell_time()
        assert report.considered_events == 2
        assert report.sample_count == 1
        assert report.average_seconds == pytest.approx(12.0)

    def test_custom_percentiles(self, repo):
        repo.save_many([_event(dwell=float(v)) for v in range(1, 11)])
        report = build_dwell_time_analytics(repo).dwell_time(
            percentiles=[0.0, 50.0, 100.0]
        )
        assert report.percentile(0.0) == pytest.approx(1.0)
        assert report.percentile(100.0) == pytest.approx(10.0)
        assert report.percentile(50.0) == pytest.approx(5.5)

    def test_per_source_statistics(self, repo):
        repo.save(_event(dwell=10.0, source="indoor_a"))
        repo.save(_event(dwell=20.0, source="indoor_a"))
        repo.save(_event(dwell=40.0, source="indoor_b"))
        report = build_dwell_time_analytics(repo).dwell_time()
        a = report.source("indoor_a")
        b = report.source("indoor_b")
        assert a is not None and b is not None
        assert a.average_seconds == pytest.approx(15.0)
        assert b.average_seconds == pytest.approx(40.0)

    def test_time_window_filtering(self, repo):
        repo.save(_event(dwell=10.0, timestamp=BASE_TS))
        repo.save(_event(dwell=99.0, timestamp=BASE_TS + timedelta(hours=3)))
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        report = build_dwell_time_analytics(repo).dwell_time(window)
        assert report.sample_count == 1
        assert report.maximum_seconds == pytest.approx(10.0)

    def test_source_filtering(self, repo):
        repo.save(_event(dwell=10.0, source="indoor_a"))
        repo.save(_event(dwell=99.0, source="indoor_b"))
        report = build_dwell_time_analytics(repo).dwell_time(
            AnalyticsWindow(sources=("indoor_a",))
        )
        assert report.sample_count == 1
        assert report.maximum_seconds == pytest.approx(10.0)

    def test_event_type_filtering(self, repo):
        repo.save(_event(dwell=10.0, event_type="linger"))
        repo.save(_event(dwell=99.0, event_type="idle"))
        report = build_dwell_time_analytics(repo).dwell_time(
            event_types=("linger",)
        )
        assert report.sample_count == 1
        assert report.maximum_seconds == pytest.approx(10.0)

    def test_persists_across_reopen(self, tmp_path):
        path = str(tmp_path / "events.db")
        first = SQLiteEventRepository(path)
        first.save_many([_event(dwell=v) for v in (5.0, 15.0)])
        first.close()

        second = SQLiteEventRepository(path)
        try:
            report = build_dwell_time_analytics(second).dwell_time()
            assert report.sample_count == 2
            assert report.average_seconds == pytest.approx(10.0)
        finally:
            second.close()


# ──────────────────────────────────────────────────────────────
# Factory-built repository + AnalyticsEngine façade
# ──────────────────────────────────────────────────────────────
class TestEngineOverFactoryRepository:
    def test_engine_over_factory_repository(self):
        repository = StorageFactory().create(StorageConfig.sqlite(":memory:"))
        try:
            repository.save_many([_event(dwell=v) for v in (10.0, 30.0)])
            engine = AnalyticsEngine(repository)
            report = engine.dwell_time.dwell_time()
            assert report.average_seconds == pytest.approx(20.0)
            assert report.sample_count == 2
        finally:
            repository.close()

    def test_dwell_time_does_not_mutate_store(self, repo):
        repo.save_many([_event(dwell=v) for v in (10.0, 20.0)])
        before = repo.count(EventQuery())
        build_dwell_time_analytics(repo).dwell_time()
        assert repo.count(EventQuery()) == before


# ──────────────────────────────────────────────────────────────
# Concrete CV events carrying dwell time
# ──────────────────────────────────────────────────────────────
@requires_cv_events
class TestDwellTimeWithCvEvents:
    def _payload(self, **extra: Any) -> dict[str, Any]:
        payload = {"track_id": 1, "frame": 1, "time_sec": 1.0}
        payload.update(extra)
        return payload

    def test_cv_purchase_events_dwell(self, repo):
        repo.save(
            PurchaseEvent(
                source="indoor_camera",
                payload=self._payload(cashier_seconds=8.0),
            )
        )
        repo.save(
            PurchaseEvent(
                source="indoor_camera",
                payload=self._payload(cashier_seconds=12.0),
            )
        )
        report = build_dwell_time_analytics(repo).dwell_time()
        assert report.sample_count == 2
        assert report.average_seconds == pytest.approx(10.0)
        summary = report.source("indoor_camera")
        assert summary is not None
        assert summary.sample_count == 2

    def test_cv_entry_events_have_no_dwell(self, repo):
        # Entry events carry no cashier_seconds; they must be considered but
        # contribute no sample, never raising.
        repo.save(EntryEvent(source="entrance", payload=self._payload()))
        report = build_dwell_time_analytics(repo).dwell_time()
        assert report.considered_events == 1
        assert report.sample_count == 0
        assert report.is_empty is True

    def test_mixed_cv_stream(self, repo):
        repo.save(EntryEvent(source="entrance", payload=self._payload()))
        repo.save(
            PurchaseEvent(
                source="indoor_camera",
                payload=self._payload(cashier_seconds=6.0),
            )
        )
        report = build_dwell_time_analytics(repo).dwell_time()
        assert report.considered_events == 2
        assert report.sample_count == 1
        assert report.maximum_seconds == pytest.approx(6.0)
