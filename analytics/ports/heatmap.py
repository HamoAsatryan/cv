"""
analytics/ports/heatmap.py
--------------------------
The Movement-Heatmap analytics *port* and its result value objects — the second
milestone of the Analytics Engine.

A movement heatmap answers "where in the monitored space do people appear most
often?" by binning the positional data carried on events into a 2D grid of
counts. It is the spatial counterpart to the conversion metric
(PLATFORM_ARCHITECTURE §1.4 ``generate_movement_heatmap``;
IMPLEMENTATION_PLAN_V2 Milestone 4, acceptance criterion "heatmaps generated
from event data" with "edge case handling for empty datasets").

``HeatmapAnalytics`` is an abstraction (a Clean Architecture port): the future
Business Logic / UI layers depend on this interface, not on any concrete
implementation, and the interface is expressed purely in domain terms
(``HeatmapGrid`` + ``AnalyticsWindow`` in, ``HeatmapReport`` out) with no
storage, query, or backend leakage. The concrete implementation reads events
exclusively through the ``EventRepository`` abstraction (see
``analytics.heatmap.event_heatmap_analytics``).

The value objects are deliberately pure Python (immutable ``tuple`` grids), like
the rest of the analytics ports: this keeps the abstraction free of any array
library in its signatures and guarantees the returned result is truly immutable
(a raw ``numpy.ndarray`` would not be). Callers that want an array can build one
from :meth:`HeatmapReport.rows` without the port depending on NumPy.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass

from analytics.ports.window import AnalyticsWindow


@dataclass(frozen=True, slots=True)
class HeatmapGrid:
    """
    Immutable specification of a 2D heatmap's spatial bounds and resolution.

    The grid divides the axis-aligned rectangle ``[min_x, max_x] x
    [min_y, max_y]`` into ``rows`` * ``cols`` equally sized cells. It is the
    backend-neutral description of *how* to bin positional data; it carries no
    counts itself (those live in :class:`HeatmapReport`).

    Cell indexing:

    * ``row`` increases with ``y`` (row ``0`` is the ``min_y`` edge);
    * ``col`` increases with ``x`` (col ``0`` is the ``min_x`` edge).

    Bounds semantics: the lower bounds are inclusive and the upper bounds are
    inclusive too — a point exactly on ``max_x`` / ``max_y`` is clamped into the
    last cell rather than being dropped, so no on-edge point is lost.

    Attributes:
        min_x: Inclusive lower bound of the x axis.
        min_y: Inclusive lower bound of the y axis.
        max_x: Inclusive upper bound of the x axis (must exceed ``min_x``).
        max_y: Inclusive upper bound of the y axis (must exceed ``min_y``).
        cols: Number of columns (x resolution); must be positive.
        rows: Number of rows (y resolution); must be positive.

    Raises:
        ValueError: A bound is not finite-ordered (``max <= min``) or a
            resolution is not a positive integer.
    """

    min_x: float
    min_y: float
    max_x: float
    max_y: float
    cols: int
    rows: int

    def __post_init__(self) -> None:
        # Coerce numeric bounds to float so integer inputs behave identically.
        object.__setattr__(self, "min_x", float(self.min_x))
        object.__setattr__(self, "min_y", float(self.min_y))
        object.__setattr__(self, "max_x", float(self.max_x))
        object.__setattr__(self, "max_y", float(self.max_y))

        if not isinstance(self.cols, int) or isinstance(self.cols, bool):
            raise ValueError("cols must be an int")
        if not isinstance(self.rows, int) or isinstance(self.rows, bool):
            raise ValueError("rows must be an int")
        if self.cols <= 0:
            raise ValueError("cols must be a positive integer")
        if self.rows <= 0:
            raise ValueError("rows must be a positive integer")
        if self.max_x <= self.min_x:
            raise ValueError("max_x must be greater than min_x")
        if self.max_y <= self.min_y:
            raise ValueError("max_y must be greater than min_y")

    @property
    def cell_width(self) -> float:
        """Width of a single cell along the x axis."""
        return (self.max_x - self.min_x) / self.cols

    @property
    def cell_height(self) -> float:
        """Height of a single cell along the y axis."""
        return (self.max_y - self.min_y) / self.rows

    @property
    def cell_count(self) -> int:
        """Total number of cells (``rows * cols``)."""
        return self.rows * self.cols

    def contains(self, x: float, y: float) -> bool:
        """Return whether ``(x, y)`` lies within the (inclusive) bounds."""
        return (
            self.min_x <= x <= self.max_x and self.min_y <= y <= self.max_y
        )

    def cell_of(self, x: float, y: float) -> tuple[int, int] | None:
        """
        Map a coordinate to its ``(row, col)`` cell, or ``None`` if out of bounds.

        A point exactly on an upper bound is clamped into the last row/column so
        that the inclusive-bounds contract holds and no on-edge sample is lost.
        """
        if not self.contains(x, y):
            return None
        col = int((x - self.min_x) / self.cell_width)
        row = int((y - self.min_y) / self.cell_height)
        # Clamp the inclusive upper edge into the final cell.
        if col >= self.cols:
            col = self.cols - 1
        if row >= self.rows:
            row = self.rows - 1
        return row, col


@dataclass(frozen=True, slots=True)
class HeatmapReport:
    """
    Immutable result of a movement-heatmap computation.

    The ``cells`` grid is a ``rows``-by-``cols`` matrix of non-negative counts,
    stored as nested tuples so the whole report is deeply immutable and
    hashable. ``cells[row][col]`` is the number of positioned samples that fell
    into that cell.

    Attributes:
        grid: The :class:`HeatmapGrid` the heatmap was computed over.
        window: The :class:`AnalyticsWindow` the events were selected by.
        cells: Row-major matrix of counts (``len == grid.rows``, each inner row
            ``len == grid.cols``).
        considered_events: Number of events scanned from the repository
            (including any that carried no usable position).
        positioned_events: Number of scanned events that carried a usable
            position and fell inside ``grid`` — i.e. the number aggregated into
            ``cells``. Equal to ``sum`` of every cell.

    Raises:
        ValueError: The matrix shape disagrees with ``grid``, a count is
            negative, a count total is inconsistent with ``positioned_events``,
            or ``considered_events`` is negative or smaller than
            ``positioned_events``.
    """

    grid: HeatmapGrid
    window: AnalyticsWindow
    cells: tuple[tuple[int, ...], ...]
    considered_events: int
    positioned_events: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "cells", tuple(tuple(row) for row in self.cells)
        )

        if len(self.cells) != self.grid.rows:
            raise ValueError(
                "cells must have exactly grid.rows rows "
                f"({len(self.cells)} != {self.grid.rows})"
            )
        total = 0
        for row in self.cells:
            if len(row) != self.grid.cols:
                raise ValueError(
                    "every cells row must have exactly grid.cols columns"
                )
            for count in row:
                if count < 0:
                    raise ValueError("cell counts must be non-negative")
                total += count

        if self.considered_events < 0:
            raise ValueError("considered_events must be non-negative")
        if self.positioned_events < 0:
            raise ValueError("positioned_events must be non-negative")
        if self.positioned_events > self.considered_events:
            raise ValueError(
                "positioned_events cannot exceed considered_events"
            )
        if total != self.positioned_events:
            raise ValueError(
                "sum of cell counts must equal positioned_events "
                f"({total} != {self.positioned_events})"
            )

    @property
    def is_empty(self) -> bool:
        """Whether no positioned sample was aggregated into any cell."""
        return self.positioned_events == 0

    @property
    def max_count(self) -> int:
        """The largest single-cell count (``0`` for an empty heatmap)."""
        return max((max(row) for row in self.cells if row), default=0)

    @property
    def total_count(self) -> int:
        """Total number of samples aggregated across every cell."""
        return self.positioned_events

    def count_at(self, row: int, col: int) -> int:
        """
        Return the count at cell ``(row, col)``.

        Raises:
            IndexError: ``row`` or ``col`` is outside the grid.
        """
        if not (0 <= row < self.grid.rows and 0 <= col < self.grid.cols):
            raise IndexError(f"cell ({row}, {col}) is outside the grid")
        return self.cells[row][col]

    def rows(self) -> tuple[tuple[int, ...], ...]:
        """
        Return the count matrix as row-major nested tuples.

        Provided so a caller may build a ``numpy.ndarray`` (or any other
        representation) without this port ever depending on an array library.
        """
        return self.cells


class HeatmapAnalytics(ABC):
    """
    Abstract, backend-neutral movement-heatmap analytics port.

    Behavioral contract (must hold for every implementation):

    * **Read-only** — computing a heatmap never mutates stored events.
    * **Backend neutrality** — inputs and outputs are domain value objects only
      (``HeatmapGrid`` / ``AnalyticsWindow`` / ``HeatmapReport``); no storage or
      query types appear in any signature.
    * **Empty-safe** — an empty dataset (or one with no positioned events)
      yields an all-zero ``HeatmapReport``, never an error.
    * **Domain-typed failures** — data-access problems are raised from
      ``analytics.ports.errors`` (``AnalyticsError`` / ``DataAccessError``),
      never as raw storage or driver exceptions.
    """

    @abstractmethod
    def movement_heatmap(
        self,
        grid: HeatmapGrid,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
    ) -> HeatmapReport:
        """
        Build a movement heatmap over ``grid`` for the selected events.

        Args:
            grid: Spatial bounds and resolution to bin positions into.
            window: Time-range and source selection of events to consider.
                ``None`` (the default) means all persisted events, equivalent to
                ``AnalyticsWindow()``.
            event_types: Restrict to these event-type values (OR semantics).
                ``None`` (the default) considers every event type.

        Returns:
            A :class:`HeatmapReport` with the per-cell counts and aggregate
            totals.

        Raises:
            DataAccessError: Reading events through the repository failed.
        """
        raise NotImplementedError


__all__ = ["HeatmapGrid", "HeatmapReport", "HeatmapAnalytics"]
