"""
tests/dashboard/test_dashboard_integration.py
----------------------------------------------
Integration tests for the Dashboard Layer against the *real* Analytics Engine
reading through a *real* ``SQLiteEventRepository`` (no mocks).

These prove the composition-root scenario the architecture intends
(PLATFORM_ARCHITECTURE §1.6): events are persisted by the Storage System, the
Analytics Engine derives metrics over them purely through the ``EventRepository``
abstraction, and the Dashboard Layer aggregates those metrics into a single
immutable view purely through the *analytics* abstractions — with no knowledge
of SQLite, SQL, or the repository. Covered end to end:

* a full ``DashboardSnapshot`` combining conversion / heatmap / dwell / zone /
  realtime over a populated store;
* empty-store edge case (all sections present, empty, operational);
* historical-window and source filtering pushed all the way down to storage;
* the reused reports being byte-for-byte the analytics engine's own output
  (no duplicated calculation);
* partial refresh reusing carried-over sections;
* the ``build_dashboard`` façade over a factory-built repository + engine;
* the realtime section fed by a live ``EventBus``;
* the dashboard never mutating the store (read-only).

Isolation: in-memory / temp-file SQLite; deterministic and CI-friendly.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from analytics import AnalyticsEngine, AnalyticsWindow, HeatmapGrid
from dashboard import (
    ComponentStatus,
    Dashboard,
    DashboardConfig,
    DashboardSection,
    build_dashboard,
)
from event import Event
from local_event_bus import LocalEventBus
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
GRID = HeatmapGrid(0, 0, 100, 100, cols=4, rows=4)
CFG = DashboardConfig(
    heatmap_grid=GRID, dwell_percentiles=(50.0, 90.0)
)


def _event(
    *,
    event_type: str = "entry",
    source: str = "entrance_camera",
    zone: Any = None,
    visitor: int = 1,
    x: Any = None,
    y: Any = None,
    cashier_seconds: Any = None,
    timestamp: datetime | None = None,
) -> Event:
    # Always carry a valid CV payload so the registered "entry"/"exit"/
    # "purchase" event types round-trip through the serializer intact
    # (track_id / frame / time_sec are required by the CV event contract).
    payload: dict[str, Any] = {
        "track_id": visitor,
        "frame": 1,
        "time_sec": 1.0,
    }
    if zone is not None:
        payload["zone"] = zone
    if x is not None:
        payload["x"] = x
    if y is not None:
        payload["y"] = y
    # Purchase events additionally require a dwell duration by contract.
    if cashier_seconds is None and event_type == "purchase":
        cashier_seconds = 5.0
    if cashier_seconds is not None:
        payload["cashier_seconds"] = cashier_seconds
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


def _dashboard(repository, *, realtime=None, config=CFG) -> Dashboard:
    engine = AnalyticsEngine(repository)
    return build_dashboard(engine, realtime=realtime, config=config)


# ──────────────────────────────────────────────────────────────
# Full snapshot over a real store
# ──────────────────────────────────────────────────────────────
class TestFullSnapshotOverSQLite:
    def test_populated_store(self, repo):
        repo.save_many(
            [
                _event(event_type="entry", zone="entrance", visitor=1, x=10, y=10),
                _event(event_type="entry", zone="entrance", visitor=2, x=20, y=20),
                _event(
                    event_type="purchase",
                    source="indoor_camera",
                    zone="cashier",
                    visitor=1,
                    x=50,
                    y=50,
                    cashier_seconds=8.0,
                ),
                _event(event_type="exit", zone="exit", visitor=2, x=90, y=90),
            ]
        )
        dash = _dashboard(repo)
        snap = dash.snapshot()

        assert snap.system_status is ComponentStatus.OPERATIONAL
        assert snap.storage_status is ComponentStatus.OPERATIONAL
        assert snap.analytics_status is ComponentStatus.OPERATIONAL

        assert snap.conversion is not None
        assert snap.conversion.visitors == 2
        assert snap.conversion.purchases == 1
        assert snap.conversion.conversion_rate == pytest.approx(0.5)

        assert snap.heatmap is not None
        assert snap.heatmap.total_count == 4

        assert snap.dwell_time is not None
        assert snap.dwell_time.sample_count == 1
        assert snap.dwell_time.maximum_seconds == pytest.approx(8.0)

        assert snap.zones is not None
        assert set(snap.zones.zone_names) == {"entrance", "cashier", "exit"}

        # No realtime engine wired in this scenario.
        assert snap.realtime is None

    def test_empty_store_is_operational_and_empty(self, repo):
        snap = _dashboard(repo).snapshot()
        assert snap.system_status is ComponentStatus.OPERATIONAL
        assert snap.conversion is not None and snap.conversion.visitors == 0
        assert snap.heatmap is not None and snap.heatmap.is_empty
        assert snap.dwell_time is not None and snap.dwell_time.is_empty
        assert snap.zones is not None and snap.zones.is_empty

    def test_reports_are_the_engines_own_output(self, repo):
        # No duplicated calculation: the dashboard's reports equal exactly what
        # the analytics engine produces for the same window.
        repo.save_many(
            [
                _event(event_type="entry", zone="a", visitor=1, x=5, y=5),
                _event(event_type="purchase", zone="a", visitor=1, cashier_seconds=3.0),
            ]
        )
        engine = AnalyticsEngine(repo)
        dash = build_dashboard(engine, config=CFG)
        window = AnalyticsWindow()
        snap = dash.snapshot(window)

        assert snap.conversion == engine.conversion.conversion_rate(window)
        assert snap.zones == engine.zone.zone_report(window)
        assert snap.dwell_time == engine.dwell_time.dwell_time(
            window, percentiles=(50.0, 90.0)
        )
        assert snap.heatmap == engine.heatmap.movement_heatmap(GRID, window)


# ──────────────────────────────────────────────────────────────
# Windowing & source filtering pushed down to storage
# ──────────────────────────────────────────────────────────────
class TestFiltering:
    def test_historical_window(self, repo):
        repo.save(_event(event_type="entry", zone="a", visitor=1, timestamp=BASE_TS))
        repo.save(
            _event(
                event_type="entry",
                zone="b",
                visitor=2,
                timestamp=BASE_TS + timedelta(hours=5),
            )
        )
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        snap = _dashboard(repo).snapshot(window)
        assert snap.zones is not None
        assert snap.zones.zone_names == ("a",)
        assert snap.conversion is not None and snap.conversion.visitors == 1

    def test_source_filtering(self, repo):
        repo.save(_event(event_type="entry", source="x", zone="a", visitor=1))
        repo.save(_event(event_type="entry", source="y", zone="b", visitor=2))
        snap = _dashboard(repo).snapshot(AnalyticsWindow(sources=("x",)))
        assert snap.zones is not None
        assert snap.zones.zone_names == ("a",)


# ──────────────────────────────────────────────────────────────
# Partial refresh over a real store
# ──────────────────────────────────────────────────────────────
class TestRefreshOverSQLite:
    def test_partial_refresh_reuses_carried_sections(self, repo):
        repo.save(_event(event_type="entry", zone="a", visitor=1))
        dash = _dashboard(repo)
        first = dash.snapshot()

        # Add data, then refresh only conversion: zones must be carried over
        # (still reflecting the pre-insert state), conversion recomputed.
        repo.save(_event(event_type="entry", zone="b", visitor=2))
        second = dash.refresh(first, [DashboardSection.CONVERSION])

        assert second.zones is first.zones  # carried over verbatim
        assert second.conversion is not None
        assert second.conversion.visitors == 2  # freshly recomputed

    def test_refresh_interval_surfaced(self, repo):
        dash = _dashboard(repo, config=DashboardConfig(refresh_interval_seconds=30.0))
        assert dash.refresh_interval_seconds == 30.0
        assert dash.snapshot().refresh_interval_seconds == 30.0


# ──────────────────────────────────────────────────────────────
# Factory over a factory-built repository
# ──────────────────────────────────────────────────────────────
class TestFactoryComposition:
    def test_build_dashboard_over_factory_repository(self):
        repository = StorageFactory().create(StorageConfig.sqlite(":memory:"))
        try:
            repository.save_many(
                [
                    _event(event_type="entry", zone="a", visitor=1),
                    _event(event_type="purchase", zone="a", visitor=1),
                ]
            )
            dash = build_dashboard(AnalyticsEngine(repository), config=CFG)
            snap = dash.snapshot()
            assert snap.conversion is not None
            assert snap.conversion.purchases == 1
            assert isinstance(dash, Dashboard)
        finally:
            repository.close()

    def test_snapshot_does_not_mutate_store(self, repo):
        repo.save_many(
            [
                _event(event_type="entry", zone="a", visitor=1),
                _event(event_type="purchase", zone="a", visitor=1),
            ]
        )
        before = repo.count(EventQuery())
        dash = _dashboard(repo)
        dash.snapshot()
        dash.refresh(dash.snapshot(), [DashboardSection.ZONE])
        assert repo.count(EventQuery()) == before


# ──────────────────────────────────────────────────────────────
# Realtime section fed by a live event bus
# ──────────────────────────────────────────────────────────────
@requires_cv_events
class TestRealtimeSection:
    def _payload(self, **extra: Any) -> dict[str, Any]:
        payload = {"track_id": 1, "frame": 1, "time_sec": 1.0}
        payload.update(extra)
        return payload

    def test_live_realtime_snapshot(self, repo):
        bus = LocalEventBus()
        engine = AnalyticsEngine(repo)
        realtime = engine.realtime(bus, start=True)
        try:
            dash = build_dashboard(engine, realtime=realtime, config=CFG)

            bus.publish(
                EntryEvent(
                    source="entrance_camera",
                    payload=self._payload(track_id=1, zone="entrance"),
                )
            )
            bus.publish(
                PurchaseEvent(
                    source="indoor_camera",
                    payload=self._payload(
                        track_id=1, zone="cashier", cashier_seconds=6.0
                    ),
                )
            )

            snap = dash.snapshot()
            assert snap.realtime is not None
            assert snap.realtime.processed_events == 2
            assert snap.realtime.purchase_count == 1
            assert snap.realtime.visitor_count == 1
        finally:
            realtime.close()
