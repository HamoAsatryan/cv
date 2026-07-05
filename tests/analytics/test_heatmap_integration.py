"""
tests/analytics/test_heatmap_integration.py
--------------------------------------------
Integration tests for the movement-heatmap milestone against a *real*
``SQLiteEventRepository`` (no mocks): the heatmap engine reads persisted events
through the ``EventRepository`` abstraction end to end.

These prove the composition-root scenario the design intends (STORAGE §7,
§24.9): events are persisted by the Storage System, and the Analytics Engine
builds a movement heatmap over them purely by reading through the repository,
with no knowledge of SQLite. Covered:

* aggregation of positional data into a grid over a real store (in-memory and
  temp-file, surviving a reopen);
* empty-store edge case → all-zero report (Milestone 4 acceptance criterion);
* configurable resolution and spatial bounds;
* time-window, source, and event-type filtering pushed down to the repository;
* concrete CV events (``EntryEvent`` / ``PurchaseEvent``) carrying positions in
  their payload when the domain module is importable;
* the ``build_heatmap_analytics`` helper and ``AnalyticsEngine`` façade over a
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
    HeatmapGrid,
    build_heatmap_analytics,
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


def _event(
    *,
    x: Any = None,
    y: Any = None,
    event_type: str = "move",
    source: str = "cam",
    timestamp: datetime | None = None,
) -> Event:
    payload: dict[str, Any] = {}
    if x is not None:
        payload["x"] = x
    if y is not None:
        payload["y"] = y
    kwargs: dict[str, Any] = {"payload": payload}
    if timestamp is not None:
        kwargs["timestamp"] = timestamp
    return Event(event_type=event_type, source=source, **kwargs)


def _grid(cols: int = 2, rows: int = 2) -> HeatmapGrid:
    return HeatmapGrid(
        min_x=0.0, min_y=0.0, max_x=10.0, max_y=10.0, cols=cols, rows=rows
    )


@pytest.fixture
def repo():
    repository = SQLiteEventRepository(":memory:")
    try:
        yield repository
    finally:
        repository.close()


# ──────────────────────────────────────────────────────────────
# Heatmap over a real SQLite repository
# ──────────────────────────────────────────────────────────────
class TestHeatmapOverSQLite:
    def test_aggregation_end_to_end(self, repo):
        repo.save_many(
            [
                _event(x=1.0, y=1.0),
                _event(x=1.0, y=1.0),
                _event(x=6.0, y=6.0),
            ]
        )
        report = build_heatmap_analytics(repo).movement_heatmap(_grid())
        assert report.count_at(0, 0) == 2
        assert report.count_at(1, 1) == 1
        assert report.total_count == 3
        assert report.considered_events == 3

    def test_empty_store_all_zero(self, repo):
        report = build_heatmap_analytics(repo).movement_heatmap(_grid())
        assert report.is_empty is True
        assert report.total_count == 0
        assert report.rows() == ((0, 0), (0, 0))

    def test_out_of_bounds_and_positionless_skipped(self, repo):
        repo.save(_event(x=1.0, y=1.0))
        repo.save(_event(x=999.0, y=999.0))  # out of bounds
        repo.save(_event())  # no position
        report = build_heatmap_analytics(repo).movement_heatmap(_grid())
        assert report.considered_events == 3
        assert report.positioned_events == 1

    def test_configurable_resolution(self, repo):
        repo.save(_event(x=0.5, y=0.5))
        repo.save(_event(x=9.5, y=9.5))
        report = build_heatmap_analytics(repo).movement_heatmap(
            _grid(cols=10, rows=10)
        )
        assert report.count_at(0, 0) == 1
        assert report.count_at(9, 9) == 1

    def test_configurable_bounds(self, repo):
        grid = HeatmapGrid(
            min_x=100.0, min_y=100.0, max_x=200.0, max_y=200.0, cols=2, rows=2
        )
        repo.save(_event(x=150.0, y=150.0))
        repo.save(_event(x=1.0, y=1.0))  # outside the region
        report = build_heatmap_analytics(repo).movement_heatmap(grid)
        assert report.count_at(1, 1) == 1
        assert report.positioned_events == 1

    def test_time_window_filtering(self, repo):
        repo.save(_event(x=1.0, y=1.0, timestamp=BASE_TS))
        repo.save(
            _event(x=1.0, y=1.0, timestamp=BASE_TS + timedelta(hours=3))
        )
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        report = build_heatmap_analytics(repo).movement_heatmap(_grid(), window)
        assert report.total_count == 1

    def test_source_filtering(self, repo):
        repo.save(_event(x=1.0, y=1.0, source="indoor_a"))
        repo.save(_event(x=1.0, y=1.0, source="indoor_b"))
        report = build_heatmap_analytics(repo).movement_heatmap(
            _grid(), AnalyticsWindow(sources=("indoor_a",))
        )
        assert report.total_count == 1

    def test_event_type_filtering(self, repo):
        repo.save(_event(x=1.0, y=1.0, event_type="move"))
        repo.save(_event(x=6.0, y=6.0, event_type="idle"))
        report = build_heatmap_analytics(repo).movement_heatmap(
            _grid(), event_types=("move",)
        )
        assert report.count_at(0, 0) == 1
        assert report.total_count == 1

    def test_persists_across_reopen(self, tmp_path):
        path = str(tmp_path / "events.db")
        first = SQLiteEventRepository(path)
        first.save_many([_event(x=1.0, y=1.0) for _ in range(3)])
        first.close()

        second = SQLiteEventRepository(path)
        try:
            report = build_heatmap_analytics(second).movement_heatmap(_grid())
            assert report.count_at(0, 0) == 3
            assert report.total_count == 3
        finally:
            second.close()


# ──────────────────────────────────────────────────────────────
# Factory-built repository + AnalyticsEngine façade
# ──────────────────────────────────────────────────────────────
class TestEngineOverFactoryRepository:
    def test_engine_over_factory_repository(self):
        repository = StorageFactory().create(StorageConfig.sqlite(":memory:"))
        try:
            repository.save_many([_event(x=1.0, y=1.0) for _ in range(5)])
            engine = AnalyticsEngine(repository)
            report = engine.heatmap.movement_heatmap(_grid())
            assert report.count_at(0, 0) == 5
            assert report.total_count == 5
        finally:
            repository.close()

    def test_heatmap_does_not_mutate_store(self, repo):
        repo.save_many([_event(x=1.0, y=1.0) for _ in range(3)])
        before = repo.count(EventQuery())
        build_heatmap_analytics(repo).movement_heatmap(_grid())
        assert repo.count(EventQuery()) == before


# ──────────────────────────────────────────────────────────────
# Concrete CV events carrying positions
# ──────────────────────────────────────────────────────────────
@requires_cv_events
class TestHeatmapWithCvEvents:
    def _payload(self, **extra: Any) -> dict[str, Any]:
        payload = {"track_id": 1, "frame": 1, "time_sec": 1.0}
        payload.update(extra)
        return payload

    def test_cv_events_heatmap(self, repo):
        repo.save(
            EntryEvent(source="entrance", payload=self._payload(x=1.0, y=1.0))
        )
        repo.save(
            EntryEvent(source="entrance", payload=self._payload(x=1.0, y=1.0))
        )
        repo.save(
            PurchaseEvent(
                source="cashier",
                payload=self._payload(x=6.0, y=6.0, cashier_seconds=8.0),
            )
        )
        report = build_heatmap_analytics(repo).movement_heatmap(_grid())
        assert report.count_at(0, 0) == 2
        assert report.count_at(1, 1) == 1
        assert report.total_count == 3

    def test_cv_events_without_positions_skipped(self, repo):
        # The current CV payloads carry no x/y; the heatmap must handle that
        # gracefully (considered but not positioned), never raising.
        repo.save(EntryEvent(source="entrance", payload=self._payload()))
        report = build_heatmap_analytics(repo).movement_heatmap(_grid())
        assert report.considered_events == 1
        assert report.positioned_events == 0
        assert report.is_empty is True
