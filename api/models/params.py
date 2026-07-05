"""
api/models/params.py
---------------------
Request models: typed, validated query-parameter bundles for the read
endpoints.

Each model maps HTTP query parameters onto the platform's domain input value
objects (:class:`~analytics.AnalyticsWindow`, :class:`~analytics.HeatmapGrid`).
The API performs no analysis here — it only *translates* a request into the
platform's own domain terms, then hands off to a platform service.

Naive datetimes are interpreted as UTC (platform events are timezone-aware UTC),
so a client may pass either ``2026-01-01T00:00:00`` or ``...+00:00``.
"""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from analytics import AnalyticsWindow, HeatmapGrid
from business import Severity
from dashboard import DashboardSection


def _as_utc(value: datetime | None) -> datetime | None:
    """Interpret a naive datetime as UTC; leave aware datetimes unchanged."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class WindowParams(BaseModel):
    """
    Common analytics-window selectors: an optional time range and source filter.

    Supports the *optional historical window* and *optional source filtering*
    every read endpoint accepts.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    time_from: datetime | None = Field(
        default=None, description="Inclusive UTC lower bound on event timestamps."
    )
    time_to: datetime | None = Field(
        default=None, description="Exclusive UTC upper bound on event timestamps."
    )
    source: list[str] = Field(
        default_factory=list,
        description="Restrict to these event sources (repeatable; empty = all).",
    )

    def to_window(self) -> AnalyticsWindow:
        """
        Build the :class:`~analytics.AnalyticsWindow` this request selects.

        Raises:
            ValueError: ``time_from`` is after ``time_to`` (surfaced as HTTP 422).
        """
        return AnalyticsWindow(
            time_from=_as_utc(self.time_from),
            time_to=_as_utc(self.time_to),
            sources=tuple(self.source),
        )


class DashboardParams(WindowParams):
    """Window selectors plus optional section filtering for the dashboard."""

    section: list[DashboardSection] = Field(
        default_factory=list,
        description="Restrict the view to these sections (repeatable; empty = all).",
    )


class DwellParams(WindowParams):
    """Window selectors plus dwell-time specific filters."""

    event_type: list[str] = Field(
        default_factory=list,
        description="Restrict to these event types (repeatable; empty = all).",
    )
    percentile: list[float] = Field(
        default_factory=list,
        description="Percentiles in [0, 100] to compute (repeatable; empty = default).",
    )


class HeatmapParams(WindowParams):
    """Window selectors plus optional heatmap grid overrides."""

    event_type: list[str] = Field(
        default_factory=list,
        description="Restrict to these event types (repeatable; empty = all).",
    )
    min_x: float | None = Field(default=None, description="Grid x lower bound.")
    min_y: float | None = Field(default=None, description="Grid y lower bound.")
    max_x: float | None = Field(default=None, description="Grid x upper bound.")
    max_y: float | None = Field(default=None, description="Grid y upper bound.")
    cols: int | None = Field(default=None, ge=1, description="Grid columns.")
    rows: int | None = Field(default=None, ge=1, description="Grid rows.")

    def to_grid(self, default: HeatmapGrid) -> HeatmapGrid:
        """
        Build a :class:`~analytics.HeatmapGrid`, filling omitted fields from
        ``default``.

        Raises:
            ValueError: The resulting bounds/resolution are invalid (surfaced as
                HTTP 422 by the API).
        """
        return HeatmapGrid(
            min_x=self.min_x if self.min_x is not None else default.min_x,
            min_y=self.min_y if self.min_y is not None else default.min_y,
            max_x=self.max_x if self.max_x is not None else default.max_x,
            max_y=self.max_y if self.max_y is not None else default.max_y,
            cols=self.cols if self.cols is not None else default.cols,
            rows=self.rows if self.rows is not None else default.rows,
        )


class BusinessParams(WindowParams):
    """Window selectors plus an optional rule-id filter for evaluation."""

    rule_id: list[str] = Field(
        default_factory=list,
        description="Restrict evaluation to these rule ids (repeatable; empty = all).",
    )


class RecommendationParams(WindowParams):
    """Window selectors for a recommendation pass."""


class HighPriorityParams(WindowParams):
    """Window selectors plus the minimum severity for high-priority filtering."""

    min_severity: Severity = Field(
        default=Severity.HIGH,
        description="Minimum severity to include (default: high).",
    )


__all__ = [
    "WindowParams",
    "DashboardParams",
    "DwellParams",
    "HeatmapParams",
    "BusinessParams",
    "RecommendationParams",
    "HighPriorityParams",
]
