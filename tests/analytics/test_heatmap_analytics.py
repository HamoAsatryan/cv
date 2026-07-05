"""
tests/analytics/test_heatmap_analytics.py
------------------------------------------
Unit tests for the Analytics Engine's movement-heatmap milestone
(PLATFORM_ARCHITECTURE §1.4 ``generate_movement_heatmap``;
IMPLEMENTATION_PLAN_V2 Milestone 4).

Layered like the conversion suite:

* **Value objects** — ``HeatmapGrid`` (bounds/resolution validation, cell
  mapping, clamping) and ``HeatmapReport`` (shape/consistency validation,
  immutability, derived properties).
* **Port structure** — ``HeatmapAnalytics`` is abstract with the declared method
  surface; incomplete subclasses cannot be instantiated.
* **Behavioral contract** — ``EventHeatmapAnalytics`` over a fake
  ``EventRepository``: correct binning/aggregation, configurable resolution and
  bounds, out-of-bounds and position-less events skipped, empty-dataset edge
  case, window/source/event-type forwarding into the query, injectable payload
  keys, storage-error translation to ``DataAccessError``, lazy streaming, and
  the read-only guarantee.

The fake repository reads only through the ``EventRepository`` interface, so
these tests prove the heatmap engine depends solely on that abstraction (no
concrete backend), exercising it exactly as any real backend would be.
"""

from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

import pytest

from analytics import (
    AnalyticsWindow,
    DataAccessError,
    EventHeatmapAnalytics,
    HeatmapAnalytics,
    HeatmapGrid,
    HeatmapReport,
    build_heatmap_analytics,
)
from analytics.factory import AnalyticsEngine
from event import Event
from event_bus import EventBus
from storage.ports.errors import ReadError, StorageError
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import EventQuery, Page

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


# ──────────────────────────────────────────────────────────────
# Test doubles
# ──────────────────────────────────────────────────────────────
class _FakeRepository(EventRepository):
    """
    In-memory repository that applies ``EventQuery`` filters, used to exercise
    the heatmap engine purely through the ``EventRepository`` abstraction.

    Records every ``EventQuery`` handed to ``stream`` so tests can assert a
    window/event-type filter is faithfully translated into the query issued, and
    tracks whether streaming was performed lazily.
    """

    def __init__(self) -> None:
        self._events: list[Event] = []
        self.stream_queries: list[EventQuery] = []
        self.streamed: int = 0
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
        for event in self._events:
            if self._matches(event, query):
                self.streamed += 1
                yield event

    # ── Unused-by-heatmap surface (kept minimal but valid) ─────────────────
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
    event_type: str = "move",
    source: str = "cam",
    timestamp: Optional[datetime] = None,
    payload: Optional[dict[str, Any]] = None,
) -> Event:
    kwargs: dict[str, Any] = {"payload": payload or {}}
    if timestamp is not None:
        kwargs["timestamp"] = timestamp
    return Event(event_type=event_type, source=source, **kwargs)


def _at(x: Any, y: Any, **extra: Any) -> dict[str, Any]:
    return {"x": x, "y": y, **extra}


@pytest.fixture
def repo() -> _FakeRepository:
    return _FakeRepository()


def _unit_grid(cols: int = 2, rows: int = 2) -> HeatmapGrid:
    """A 0..10 x 0..10 grid with the given resolution."""
    return HeatmapGrid(
        min_x=0.0, min_y=0.0, max_x=10.0, max_y=10.0, cols=cols, rows=rows
    )


# ──────────────────────────────────────────────────────────────
# HeatmapGrid value object
# ──────────────────────────────────────────────────────────────
class TestHeatmapGrid:
    def test_holds_and_coerces_bounds(self):
        grid = HeatmapGrid(min_x=0, min_y=0, max_x=4, max_y=8, cols=2, rows=4)
        assert grid.min_x == 0.0 and isinstance(grid.min_x, float)
        assert grid.max_y == 8.0
        assert grid.cols == 2 and grid.rows == 4

    def test_cell_dimensions(self):
        grid = HeatmapGrid(
            min_x=0.0, min_y=0.0, max_x=10.0, max_y=20.0, cols=5, rows=4
        )
        assert grid.cell_width == pytest.approx(2.0)
        assert grid.cell_height == pytest.approx(5.0)
        assert grid.cell_count == 20

    def test_is_immutable(self):
        grid = _unit_grid()
        with pytest.raises(Exception):
            grid.cols = 3  # type: ignore[misc]

    def test_is_hashable(self):
        assert hash(_unit_grid()) is not None

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"max_x": 0.0},  # max_x == min_x
            {"max_x": -1.0},  # max_x < min_x
            {"max_y": 0.0},  # max_y == min_y
        ],
    )
    def test_rejects_degenerate_bounds(self, kwargs):
        base = {
            "min_x": 0.0,
            "min_y": 0.0,
            "max_x": 10.0,
            "max_y": 10.0,
            "cols": 2,
            "rows": 2,
        }
        base.update(kwargs)
        with pytest.raises(ValueError):
            HeatmapGrid(**base)

    @pytest.mark.parametrize("bad", [0, -1])
    def test_rejects_nonpositive_resolution(self, bad):
        with pytest.raises(ValueError):
            HeatmapGrid(
                min_x=0.0, min_y=0.0, max_x=1.0, max_y=1.0, cols=bad, rows=1
            )
        with pytest.raises(ValueError):
            HeatmapGrid(
                min_x=0.0, min_y=0.0, max_x=1.0, max_y=1.0, cols=1, rows=bad
            )

    def test_rejects_boolean_resolution(self):
        with pytest.raises(ValueError):
            HeatmapGrid(
                min_x=0.0, min_y=0.0, max_x=1.0, max_y=1.0,
                cols=True, rows=1,  # type: ignore[arg-type]
            )

    def test_cell_of_maps_quadrants(self):
        grid = _unit_grid(cols=2, rows=2)  # each cell 5x5
        assert grid.cell_of(1.0, 1.0) == (0, 0)  # bottom-left in x/y terms
        assert grid.cell_of(6.0, 1.0) == (0, 1)
        assert grid.cell_of(1.0, 6.0) == (1, 0)
        assert grid.cell_of(6.0, 6.0) == (1, 1)

    def test_cell_of_clamps_upper_edge(self):
        grid = _unit_grid(cols=2, rows=2)
        # Points exactly on the inclusive upper bound land in the last cell.
        assert grid.cell_of(10.0, 10.0) == (1, 1)
        assert grid.cell_of(10.0, 0.0) == (0, 1)

    def test_cell_of_lower_edge_inclusive(self):
        grid = _unit_grid(cols=2, rows=2)
        assert grid.cell_of(0.0, 0.0) == (0, 0)

    @pytest.mark.parametrize(
        "x,y",
        [(-0.1, 5.0), (10.1, 5.0), (5.0, -0.1), (5.0, 10.1)],
    )
    def test_cell_of_out_of_bounds_is_none(self, x, y):
        assert _unit_grid().cell_of(x, y) is None

    def test_contains(self):
        grid = _unit_grid()
        assert grid.contains(0.0, 0.0)
        assert grid.contains(10.0, 10.0)
        assert not grid.contains(-1.0, 5.0)


# ──────────────────────────────────────────────────────────────
# HeatmapReport value object
# ──────────────────────────────────────────────────────────────
class TestHeatmapReport:
    def _report(self, cells, considered=None, positioned=None) -> HeatmapReport:
        grid = HeatmapGrid(
            min_x=0.0,
            min_y=0.0,
            max_x=float(len(cells[0])),
            max_y=float(len(cells)),
            cols=len(cells[0]),
            rows=len(cells),
        )
        total = sum(sum(row) for row in cells)
        return HeatmapReport(
            grid=grid,
            window=AnalyticsWindow(),
            cells=cells,
            considered_events=considered if considered is not None else total,
            positioned_events=positioned if positioned is not None else total,
        )

    def test_coerces_cells_to_nested_tuples(self):
        report = self._report([[1, 0], [0, 2]])
        assert report.cells == ((1, 0), (0, 2))
        assert isinstance(report.cells, tuple)
        assert all(isinstance(row, tuple) for row in report.cells)

    def test_is_immutable(self):
        report = self._report([[1, 0], [0, 0]])
        with pytest.raises(Exception):
            report.cells = ((0, 0), (0, 0))  # type: ignore[misc]

    def test_derived_properties(self):
        report = self._report([[1, 4], [0, 2]])
        assert report.total_count == 7
        assert report.max_count == 4
        assert report.is_empty is False
        assert report.count_at(0, 1) == 4

    def test_empty_report(self):
        report = self._report([[0, 0], [0, 0]])
        assert report.is_empty is True
        assert report.max_count == 0
        assert report.total_count == 0

    def test_rows_returns_matrix(self):
        report = self._report([[1, 0], [0, 2]])
        assert report.rows() == ((1, 0), (0, 2))

    def test_count_at_out_of_range_raises(self):
        report = self._report([[1, 0], [0, 2]])
        with pytest.raises(IndexError):
            report.count_at(5, 0)
        with pytest.raises(IndexError):
            report.count_at(0, -1)

    def test_rejects_wrong_row_count(self):
        grid = _unit_grid(cols=2, rows=2)
        with pytest.raises(ValueError):
            HeatmapReport(
                grid=grid,
                window=AnalyticsWindow(),
                cells=((0, 0),),  # only 1 row, grid wants 2
                considered_events=0,
                positioned_events=0,
            )

    def test_rejects_wrong_col_count(self):
        grid = _unit_grid(cols=2, rows=2)
        with pytest.raises(ValueError):
            HeatmapReport(
                grid=grid,
                window=AnalyticsWindow(),
                cells=((0, 0, 0), (0, 0, 0)),
                considered_events=0,
                positioned_events=0,
            )

    def test_rejects_negative_cell(self):
        grid = _unit_grid(cols=2, rows=2)
        with pytest.raises(ValueError):
            HeatmapReport(
                grid=grid,
                window=AnalyticsWindow(),
                cells=((-1, 0), (0, 0)),
                considered_events=0,
                positioned_events=0,
            )

    def test_rejects_sum_inconsistent_with_positioned(self):
        grid = _unit_grid(cols=2, rows=2)
        with pytest.raises(ValueError):
            HeatmapReport(
                grid=grid,
                window=AnalyticsWindow(),
                cells=((1, 1), (0, 0)),  # sums to 2
                considered_events=5,
                positioned_events=5,  # but claims 5
            )

    def test_rejects_positioned_exceeding_considered(self):
        grid = _unit_grid(cols=2, rows=2)
        with pytest.raises(ValueError):
            HeatmapReport(
                grid=grid,
                window=AnalyticsWindow(),
                cells=((3, 0), (0, 0)),
                considered_events=2,
                positioned_events=3,
            )


# ──────────────────────────────────────────────────────────────
# Port structure
# ──────────────────────────────────────────────────────────────
class TestPortStructure:
    def test_port_is_abstract(self):
        with pytest.raises(TypeError):
            HeatmapAnalytics()  # type: ignore[abstract]

    def test_declares_method_surface(self):
        assert "movement_heatmap" in HeatmapAnalytics.__abstractmethods__

    def test_incomplete_subclass_cannot_instantiate(self):
        class Partial(HeatmapAnalytics):
            pass

        with pytest.raises(TypeError):
            Partial()  # type: ignore[abstract]

    def test_movement_heatmap_window_defaults_to_none(self):
        sig = inspect.signature(HeatmapAnalytics.movement_heatmap)
        assert sig.parameters["window"].default is None
        assert sig.parameters["event_types"].default is None

    def test_implementation_is_a_heatmap_analytics(self, repo):
        assert isinstance(EventHeatmapAnalytics(repo), HeatmapAnalytics)


# ──────────────────────────────────────────────────────────────
# Heatmap computation / aggregation
# ──────────────────────────────────────────────────────────────
class TestHeatmapComputation:
    def test_single_point(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0)))
        report = EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert report.count_at(0, 0) == 1
        assert report.total_count == 1
        assert report.considered_events == 1
        assert report.positioned_events == 1

    def test_multiple_points_same_cell_aggregate(self, repo):
        for _ in range(4):
            repo.add(_event(payload=_at(2.0, 2.0)))
        report = EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert report.count_at(0, 0) == 4
        assert report.max_count == 4
        assert report.total_count == 4

    def test_points_spread_across_cells(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0)))  # (0,0)
        repo.add(_event(payload=_at(6.0, 1.0)))  # (0,1)
        repo.add(_event(payload=_at(1.0, 6.0)))  # (1,0)
        repo.add(_event(payload=_at(6.0, 6.0)))  # (1,1)
        report = EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert report.rows() == ((1, 1), (1, 1))
        assert report.total_count == 4

    def test_empty_dataset_all_zero(self, repo):
        report = EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert report.is_empty is True
        assert report.total_count == 0
        assert report.considered_events == 0
        assert report.rows() == ((0, 0), (0, 0))

    def test_out_of_bounds_points_skipped(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0)))  # in
        repo.add(_event(payload=_at(50.0, 50.0)))  # out
        repo.add(_event(payload=_at(-5.0, 1.0)))  # out
        report = EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert report.considered_events == 3
        assert report.positioned_events == 1
        assert report.total_count == 1

    def test_events_without_position_skipped(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0)))
        repo.add(_event(payload={"track_id": 7}))  # no x/y
        repo.add(_event(payload={"x": 1.0}))  # partial (no y)
        report = EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert report.considered_events == 3
        assert report.positioned_events == 1

    def test_non_numeric_and_boolean_positions_skipped(self, repo):
        repo.add(_event(payload=_at("left", "top")))
        repo.add(_event(payload=_at(True, False)))
        repo.add(_event(payload=_at(None, None)))
        report = EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert report.considered_events == 3
        assert report.positioned_events == 0

    def test_integer_coordinates_supported(self, repo):
        repo.add(_event(payload=_at(1, 1)))
        report = EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert report.count_at(0, 0) == 1


# ──────────────────────────────────────────────────────────────
# Configurable resolution and bounds
# ──────────────────────────────────────────────────────────────
class TestConfigurableGrid:
    def test_configurable_resolution(self, repo):
        repo.add(_event(payload=_at(0.5, 0.5)))
        repo.add(_event(payload=_at(9.5, 9.5)))
        grid = _unit_grid(cols=10, rows=10)  # 1x1 cells
        report = EventHeatmapAnalytics(repo).movement_heatmap(grid)
        assert report.count_at(0, 0) == 1
        assert report.count_at(9, 9) == 1
        assert len(report.cells) == 10
        assert len(report.cells[0]) == 10

    def test_configurable_bounds_offset_region(self, repo):
        # A grid that only covers x,y in [100, 200]; points outside are skipped.
        grid = HeatmapGrid(
            min_x=100.0, min_y=100.0, max_x=200.0, max_y=200.0, cols=2, rows=2
        )
        repo.add(_event(payload=_at(150.0, 150.0)))  # center -> (1,1)
        repo.add(_event(payload=_at(0.0, 0.0)))  # outside -> skipped
        report = EventHeatmapAnalytics(repo).movement_heatmap(grid)
        assert report.count_at(1, 1) == 1
        assert report.positioned_events == 1
        assert report.considered_events == 2

    def test_asymmetric_resolution(self, repo):
        grid = HeatmapGrid(
            min_x=0.0, min_y=0.0, max_x=10.0, max_y=10.0, cols=1, rows=5
        )
        repo.add(_event(payload=_at(5.0, 1.0)))  # row 0
        repo.add(_event(payload=_at(5.0, 9.0)))  # row 4
        report = EventHeatmapAnalytics(repo).movement_heatmap(grid)
        assert report.count_at(0, 0) == 1
        assert report.count_at(4, 0) == 1

    def test_rejects_non_grid_argument(self, repo):
        with pytest.raises(ValueError):
            EventHeatmapAnalytics(repo).movement_heatmap(
                "not-a-grid"  # type: ignore[arg-type]
            )


# ──────────────────────────────────────────────────────────────
# Window / source / event-type forwarding into the repository query
# ──────────────────────────────────────────────────────────────
class TestQueryTranslation:
    def test_none_window_streams_all(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0)))
        report = EventHeatmapAnalytics(repo).movement_heatmap(
            _unit_grid(), None
        )
        assert report.window == AnalyticsWindow()
        assert report.total_count == 1

    def test_forwards_time_window(self, repo):
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid(), window)
        q = repo.stream_queries[-1]
        assert q.time_from == window.time_from
        assert q.time_to == window.time_to

    def test_forwards_sources(self, repo):
        window = AnalyticsWindow(sources=("indoor_camera",))
        EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid(), window)
        assert repo.stream_queries[-1].sources == ("indoor_camera",)

    def test_forwards_event_types(self, repo):
        EventHeatmapAnalytics(repo).movement_heatmap(
            _unit_grid(), event_types=["move", "dwell"]
        )
        assert repo.stream_queries[-1].event_types == ("move", "dwell")

    def test_time_window_actually_filters(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0), timestamp=BASE_TS))
        repo.add(
            _event(
                payload=_at(1.0, 1.0),
                timestamp=BASE_TS + timedelta(hours=2),
            )
        )
        window = AnalyticsWindow(
            time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
        )
        report = EventHeatmapAnalytics(repo).movement_heatmap(
            _unit_grid(), window
        )
        assert report.total_count == 1

    def test_source_filter_actually_filters(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0), source="a"))
        repo.add(_event(payload=_at(1.0, 1.0), source="b"))
        report = EventHeatmapAnalytics(repo).movement_heatmap(
            _unit_grid(), AnalyticsWindow(sources=("a",))
        )
        assert report.total_count == 1

    def test_event_type_filter_actually_filters(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0), event_type="move"))
        repo.add(_event(payload=_at(6.0, 6.0), event_type="idle"))
        report = EventHeatmapAnalytics(repo).movement_heatmap(
            _unit_grid(), event_types=("move",)
        )
        assert report.count_at(0, 0) == 1
        assert report.total_count == 1

    def test_rejects_empty_event_type_value(self, repo):
        with pytest.raises(ValueError):
            EventHeatmapAnalytics(repo).movement_heatmap(
                _unit_grid(), event_types=("move", "")
            )


# ──────────────────────────────────────────────────────────────
# Injectable payload coordinate keys
# ──────────────────────────────────────────────────────────────
class TestInjectableKeys:
    def test_custom_coordinate_keys(self, repo):
        repo.add(_event(payload={"px": 1.0, "py": 1.0}))
        analytics = EventHeatmapAnalytics(repo, x_key="px", y_key="py")
        report = analytics.movement_heatmap(_unit_grid())
        assert report.count_at(0, 0) == 1

    def test_rejects_empty_key(self, repo):
        with pytest.raises(ValueError):
            EventHeatmapAnalytics(repo, x_key="")
        with pytest.raises(ValueError):
            EventHeatmapAnalytics(repo, y_key="")


# ──────────────────────────────────────────────────────────────
# Error translation (§16-style boundary translation)
# ──────────────────────────────────────────────────────────────
class TestErrorTranslation:
    def test_storage_error_becomes_data_access_error(self, repo):
        repo.fail = ReadError("db exploded")
        with pytest.raises(DataAccessError):
            EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())

    def test_original_storage_error_preserved_as_cause(self, repo):
        original = ReadError("db exploded")
        repo.fail = original
        try:
            EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        except DataAccessError as exc:
            assert exc.__cause__ is original
        else:  # pragma: no cover - the call must raise
            pytest.fail("expected DataAccessError")


# ──────────────────────────────────────────────────────────────
# Factory / façade composition
# ──────────────────────────────────────────────────────────────
class TestComposition:
    def test_build_returns_the_abstraction(self, repo):
        analytics = build_heatmap_analytics(repo)
        assert isinstance(analytics, HeatmapAnalytics)

    def test_build_passes_custom_keys(self, repo):
        repo.add(_event(payload={"px": 1.0, "py": 1.0}))
        analytics = build_heatmap_analytics(repo, x_key="px", y_key="py")
        assert analytics.movement_heatmap(_unit_grid()).count_at(0, 0) == 1

    def test_engine_exposes_heatmap_abstraction(self, repo):
        engine = AnalyticsEngine(repo)
        assert isinstance(engine.heatmap, HeatmapAnalytics)

    def test_engine_heatmap_works(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0)))
        engine = AnalyticsEngine(repo)
        assert engine.heatmap.movement_heatmap(_unit_grid()).total_count == 1

    def test_engine_accepts_injected_heatmap(self, repo):
        sentinel = EventHeatmapAnalytics(repo)
        engine = AnalyticsEngine(repo, heatmap=sentinel)
        assert engine.heatmap is sentinel


# ──────────────────────────────────────────────────────────────
# Read-only guarantee & lazy streaming
# ──────────────────────────────────────────────────────────────
class TestReadOnly:
    def test_heatmap_does_not_write(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0)))
        before = len(repo._events)
        EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        assert len(repo._events) == before

    def test_uses_streaming_not_bulk_load(self, repo):
        repo.add(_event(payload=_at(1.0, 1.0)))
        EventHeatmapAnalytics(repo).movement_heatmap(_unit_grid())
        # It read events via the lazy stream path (bounded memory), not query().
        assert repo.streamed == 1
        assert len(repo.stream_queries) == 1

    def test_missing_event_lookup_untouched(self, repo):
        assert repo.get(uuid4()) is None
