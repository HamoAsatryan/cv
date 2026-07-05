"""
analytics/heatmap/event_heatmap_analytics.py
--------------------------------------------
The concrete Movement-Heatmap implementation: a 2D heatmap built from the
positional data persisted on events, read exclusively through the
``EventRepository`` abstraction.

``EventHeatmapAnalytics`` implements the ``HeatmapAnalytics`` port. It depends
**only** on the storage *abstraction* (``EventRepository`` + ``EventQuery`` from
``storage.ports``) and on the domain event vocabulary (``Event`` /
``EventType``). It never imports a concrete backend (no SQLite, no driver), so
it works unchanged against any repository — SQLite today, PostgreSQL /
ClickHouse / Redis / Kafka later — exactly as the Storage design intends
analytics to plug in as an ``EventRepository`` reader
(STORAGE_SYSTEM_DESIGN.md §7, §24.9).

Memory: events are consumed lazily through ``repository.stream`` and folded into
a fixed-size grid one at a time, so peak memory is bounded by the grid
(``rows * cols``), never by the number of events. Nothing materializes the full
result set — this is the "large scans / replay" access pattern the Storage
System exposes ``stream`` for (STORAGE §18).

Positions are read from each event's ``payload`` under injectable coordinate
keys (default ``"x"`` / ``"y"``). An event whose payload lacks a usable numeric
position is counted as *considered* but contributes no sample, so heterogeneous
event streams (e.g. line-crossing events that carry no coordinate) are handled
gracefully rather than raising.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from analytics.ports.errors import DataAccessError
from analytics.ports.heatmap import HeatmapAnalytics, HeatmapGrid, HeatmapReport
from analytics.ports.window import AnalyticsWindow
from storage.ports.errors import StorageError
from storage.ports.event_repository import EventRepository
from storage.ports.query import EventQuery


class EventHeatmapAnalytics(HeatmapAnalytics):
    """
    Movement-heatmap analytics backed by an ``EventRepository``.

    Args:
        repository: The event repository to read from (any ``EventRepository``
            implementation). The analytics engine does not own its lifecycle and
            never closes it.
        x_key: The ``payload`` key holding a sample's x coordinate. Defaults to
            ``"x"``.
        y_key: The ``payload`` key holding a sample's y coordinate. Defaults to
            ``"y"``.

    The coordinate keys are injectable so the heatmap is not hard-wired to a
    single payload schema and stays unit-testable with arbitrary events.

    Raises:
        ValueError: A coordinate key is empty.
    """

    def __init__(
        self,
        repository: EventRepository,
        *,
        x_key: str = "x",
        y_key: str = "y",
    ) -> None:
        self._x_key = str(x_key)
        self._y_key = str(y_key)
        for name, value in (("x_key", self._x_key), ("y_key", self._y_key)):
            if not value:
                raise ValueError(f"{name} must be a non-empty payload key")
        self._repository = repository

    def movement_heatmap(
        self,
        grid: HeatmapGrid,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
    ) -> HeatmapReport:
        if not isinstance(grid, HeatmapGrid):
            raise ValueError("grid must be a HeatmapGrid")
        window = window if window is not None else AnalyticsWindow()
        types = self._normalise_event_types(event_types)

        # Mutable accumulator: a fixed-size (rows x cols) grid of counts. Peak
        # memory is bounded by the grid, not by the number of events.
        counts: list[list[int]] = [
            [0] * grid.cols for _ in range(grid.rows)
        ]
        considered = 0
        positioned = 0

        query = EventQuery(
            event_types=types,
            sources=window.sources,
            time_from=window.time_from,
            time_to=window.time_to,
        )
        for event in self._stream(query):
            considered += 1
            position = self._position_of(event.payload)
            if position is None:
                continue
            cell = grid.cell_of(position[0], position[1])
            if cell is None:
                continue
            row, col = cell
            counts[row][col] += 1
            positioned += 1

        return HeatmapReport(
            grid=grid,
            window=window,
            cells=tuple(tuple(row) for row in counts),
            considered_events=considered,
            positioned_events=positioned,
        )

    def _stream(self, query: EventQuery) -> Iterable[Any]:
        """Lazily stream matching events, translating storage errors."""
        try:
            yield from self._repository.stream(query)
        except StorageError as exc:
            # Translate at the boundary so heatmap consumers never see a
            # storage/driver error type.
            raise DataAccessError(
                f"failed to stream events for heatmap: {exc}"
            ) from exc

    def _position_of(
        self, payload: dict[str, Any]
    ) -> tuple[float, float] | None:
        """
        Extract a numeric ``(x, y)`` position from a payload, or ``None``.

        Booleans are rejected (``bool`` is a subclass of ``int`` in Python but a
        boolean is never a coordinate); a missing or non-numeric coordinate
        yields ``None`` so the event is skipped rather than raising.
        """
        x = self._coordinate(payload.get(self._x_key))
        y = self._coordinate(payload.get(self._y_key))
        if x is None or y is None:
            return None
        return x, y

    @staticmethod
    def _coordinate(value: Any) -> float | None:
        """Coerce a payload value to a float coordinate, or ``None``."""
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        return None

    @staticmethod
    def _normalise_event_types(
        event_types: Iterable[str] | None,
    ) -> tuple[str, ...]:
        """Validate and freeze the optional event-type filter."""
        if event_types is None:
            return ()
        normalised = tuple(str(value) for value in event_types)
        for value in normalised:
            if not value:
                raise ValueError("event_types must not contain empty values")
        return normalised


__all__ = ["EventHeatmapAnalytics"]
