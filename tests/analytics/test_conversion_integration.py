"""
tests/analytics/test_conversion_integration.py
-----------------------------------------------
Integration tests for the Analytics Engine's first milestone against a *real*
``SQLiteEventRepository`` (no mocks): the analytics engine reads persisted
events through the ``EventRepository`` abstraction end to end.

These prove the composition-root scenario the design intends (STORAGE §7,
§24.9): events are persisted by the Storage System, and the Analytics Engine
computes conversion rate over them purely by reading through the repository,
with no knowledge of SQLite. Covered:

* conversion rate over a real store (in-memory and temp-file);
* empty-store edge case → ``0.0`` (Milestone 4 acceptance criterion);
* time-window and source filtering pushed down to the repository;
* concrete CV events (``EntryEvent`` / ``PurchaseEvent`` / ``ExitEvent``) when
  the domain module is importable;
* the ``build_conversion_analytics`` helper and ``AnalyticsEngine`` façade over
  a factory-built repository.

Isolation: in-memory / temp-file SQLite; deterministic and CI-friendly.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from analytics import (
    AnalyticsEngine,
    AnalyticsWindow,
    build_conversion_analytics,
)
from event import Event
from storage import EventQuery, SQLiteEventRepository, StorageConfig, StorageFactory

try:
    from event_types import EntryEvent, ExitEvent, PurchaseEvent

    EVENT_TYPES_AVAILABLE = True
except Exception:  # noqa: BLE001
    EVENT_TYPES_AVAILABLE = False

requires_cv_events = pytest.mark.skipif(
    not EVENT_TYPES_AVAILABLE,
    reason="event_types (concrete CV events) not importable in this environment",
)

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _event(
    event_type: str, *, source: str = "cam", timestamp: datetime | None = None
) -> Event:
    kwargs: dict = {}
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
# Conversion rate over a real SQLite repository
# ──────────────────────────────────────────────────────────────
class TestConversionOverSQLite:
    def test_basic_rate_end_to_end(self, repo):
        repo.save_many([_event("entry") for _ in range(8)])
        repo.save_many([_event("purchase") for _ in range(2)])
        repo.save_many([_event("exit") for _ in range(6)])

        report = build_conversion_analytics(repo).conversion_rate()
        assert report.visitors == 8
        assert report.purchases == 2
        assert report.exits == 6
        assert report.conversion_rate == pytest.approx(0.25)

    def test_empty_store_is_zero(self, repo):
        report = build_conversion_analytics(repo).conversion_rate()
        assert report.visitors == 0
        assert report.conversion_rate == 0.0

    def test_time_window_filtering(self, repo):
        repo.save(_event("entry", timestamp=BASE_TS))
        repo.save(_event("entry", timestamp=BASE_TS + timedelta(hours=3)))
        repo.save(_event("purchase", timestamp=BASE_TS))
        repo.save(_event("purchase", timestamp=BASE_TS + timedelta(hours=3)))

        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        report = build_conversion_analytics(repo).conversion_rate(window)
        assert report.visitors == 1
        assert report.purchases == 1
        assert report.conversion_rate == pytest.approx(1.0)

    def test_source_filtering(self, repo):
        repo.save(_event("entry", source="entrance_a"))
        repo.save(_event("entry", source="entrance_b"))
        repo.save(_event("purchase", source="entrance_a"))

        report = build_conversion_analytics(repo).conversion_rate(
            AnalyticsWindow(sources=("entrance_a",))
        )
        assert report.visitors == 1
        assert report.purchases == 1
        assert report.conversion_rate == pytest.approx(1.0)

    def test_persists_across_reopen(self, tmp_path):
        path = str(tmp_path / "events.db")
        first = SQLiteEventRepository(path)
        first.save_many([_event("entry") for _ in range(4)])
        first.save(_event("purchase"))
        first.close()

        second = SQLiteEventRepository(path)
        try:
            report = build_conversion_analytics(second).conversion_rate()
            assert report.visitors == 4
            assert report.purchases == 1
            assert report.conversion_rate == pytest.approx(0.25)
        finally:
            second.close()


# ──────────────────────────────────────────────────────────────
# Factory-built repository + AnalyticsEngine façade
# ──────────────────────────────────────────────────────────────
class TestEngineOverFactoryRepository:
    def test_engine_over_factory_repository(self):
        repository = StorageFactory().create(StorageConfig.sqlite(":memory:"))
        try:
            repository.save_many([_event("entry") for _ in range(5)])
            repository.save_many([_event("purchase") for _ in range(1)])
            engine = AnalyticsEngine(repository)
            report = engine.conversion.conversion_rate()
            assert report.visitors == 5
            assert report.purchases == 1
            assert report.conversion_rate == pytest.approx(0.2)
        finally:
            repository.close()

    def test_analytics_does_not_mutate_store(self, repo):
        repo.save_many([_event("entry") for _ in range(3)])
        before = repo.count(EventQuery())
        build_conversion_analytics(repo).conversion_rate()
        assert repo.count(EventQuery()) == before


# ──────────────────────────────────────────────────────────────
# Concrete CV events
# ──────────────────────────────────────────────────────────────
@requires_cv_events
class TestConversionWithCvEvents:
    def _cv_payload(self, **extra):
        payload = {"track_id": 1, "frame": 1, "time_sec": 1.0}
        payload.update(extra)
        return payload

    def test_cv_events_conversion(self, repo):
        repo.save(EntryEvent(source="entrance", payload=self._cv_payload()))
        repo.save(EntryEvent(source="entrance", payload=self._cv_payload()))
        repo.save(ExitEvent(source="entrance", payload=self._cv_payload()))
        repo.save(
            PurchaseEvent(
                source="cashier",
                payload=self._cv_payload(cashier_seconds=8.0),
            )
        )

        report = build_conversion_analytics(repo).conversion_rate()
        assert report.visitors == 2
        assert report.purchases == 1
        assert report.exits == 1
        assert report.conversion_rate == pytest.approx(0.5)
