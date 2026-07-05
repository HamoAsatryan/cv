"""
api/schemas/analytics.py
------------------------
Response schemas for the Analytics endpoints.

Every model here mirrors an Analytics Engine value object
(``ConversionReport``, ``DwellTimeReport``, ``HeatmapReport``, ``ZoneReport``,
``RealtimeSnapshot``) and its nested parts. The API reuses the platform's own
computed reports; these schemas only project them onto JSON.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from analytics import (
    ConversionReport,
    DwellTimeReport,
    HeatmapGrid,
    HeatmapReport,
    RealtimeSnapshot,
    SourceDwellTime,
    SourceZoneStatistics,
    ZoneReport,
    ZoneStatistics,
)

from api.schemas.common import AnalyticsWindowSchema


# ── Conversion ──────────────────────────────────────────────────────────────
class ConversionReportSchema(BaseModel):
    """Wire representation of a :class:`~analytics.ConversionReport`."""

    model_config = ConfigDict(frozen=True)

    window: AnalyticsWindowSchema
    visitors: int = Field(description="Visitor (entry) events in the window.")
    purchases: int = Field(description="Purchase events in the window.")
    exits: int = Field(description="Exit events in the window (context only).")
    conversion_rate: float = Field(description="purchases / visitors (0 if none).")
    conversion_percentage: float = Field(description="conversion_rate * 100.")

    @classmethod
    def from_domain(cls, report: ConversionReport) -> "ConversionReportSchema":
        return cls(
            window=AnalyticsWindowSchema.from_domain(report.window),
            visitors=report.visitors,
            purchases=report.purchases,
            exits=report.exits,
            conversion_rate=report.conversion_rate,
            conversion_percentage=report.conversion_percentage,
        )


# ── Dwell time ──────────────────────────────────────────────────────────────
class PercentileSchema(BaseModel):
    """A single ``(percentile, value)`` dwell-time pair."""

    model_config = ConfigDict(frozen=True)

    percentile: float = Field(description="Percentile in [0, 100].")
    value: float = Field(description="Dwell-time value (seconds) at the percentile.")


class SourceDwellTimeSchema(BaseModel):
    """Wire representation of a :class:`~analytics.SourceDwellTime`."""

    model_config = ConfigDict(frozen=True)

    source: str
    sample_count: int
    total_seconds: float
    average_seconds: float
    minimum_seconds: float
    maximum_seconds: float
    median_seconds: float

    @classmethod
    def from_domain(cls, summary: SourceDwellTime) -> "SourceDwellTimeSchema":
        return cls(
            source=summary.source,
            sample_count=summary.sample_count,
            total_seconds=summary.total_seconds,
            average_seconds=summary.average_seconds,
            minimum_seconds=summary.minimum_seconds,
            maximum_seconds=summary.maximum_seconds,
            median_seconds=summary.median_seconds,
        )


class DwellTimeReportSchema(BaseModel):
    """Wire representation of a :class:`~analytics.DwellTimeReport`."""

    model_config = ConfigDict(frozen=True)

    window: AnalyticsWindowSchema
    considered_events: int
    sample_count: int
    total_seconds: float
    average_seconds: float
    median_seconds: float
    minimum_seconds: float
    maximum_seconds: float
    percentiles: list[PercentileSchema]
    per_source: list[SourceDwellTimeSchema]
    is_empty: bool

    @classmethod
    def from_domain(cls, report: DwellTimeReport) -> "DwellTimeReportSchema":
        return cls(
            window=AnalyticsWindowSchema.from_domain(report.window),
            considered_events=report.considered_events,
            sample_count=report.sample_count,
            total_seconds=report.total_seconds,
            average_seconds=report.average_seconds,
            median_seconds=report.median_seconds,
            minimum_seconds=report.minimum_seconds,
            maximum_seconds=report.maximum_seconds,
            percentiles=[
                PercentileSchema(percentile=p, value=v)
                for p, v in report.percentiles
            ],
            per_source=[
                SourceDwellTimeSchema.from_domain(s) for s in report.per_source
            ],
            is_empty=report.is_empty,
        )


# ── Heatmap ─────────────────────────────────────────────────────────────────
class HeatmapGridSchema(BaseModel):
    """Wire representation of a :class:`~analytics.HeatmapGrid`."""

    model_config = ConfigDict(frozen=True)

    min_x: float
    min_y: float
    max_x: float
    max_y: float
    cols: int
    rows: int

    @classmethod
    def from_domain(cls, grid: HeatmapGrid) -> "HeatmapGridSchema":
        return cls(
            min_x=grid.min_x,
            min_y=grid.min_y,
            max_x=grid.max_x,
            max_y=grid.max_y,
            cols=grid.cols,
            rows=grid.rows,
        )


class HeatmapReportSchema(BaseModel):
    """Wire representation of a :class:`~analytics.HeatmapReport`."""

    model_config = ConfigDict(frozen=True)

    grid: HeatmapGridSchema
    window: AnalyticsWindowSchema
    cells: list[list[int]] = Field(description="Row-major matrix of cell counts.")
    considered_events: int
    positioned_events: int
    max_count: int
    total_count: int
    is_empty: bool

    @classmethod
    def from_domain(cls, report: HeatmapReport) -> "HeatmapReportSchema":
        return cls(
            grid=HeatmapGridSchema.from_domain(report.grid),
            window=AnalyticsWindowSchema.from_domain(report.window),
            cells=[list(row) for row in report.cells],
            considered_events=report.considered_events,
            positioned_events=report.positioned_events,
            max_count=report.max_count,
            total_count=report.total_count,
            is_empty=report.is_empty,
        )


# ── Zones ───────────────────────────────────────────────────────────────────
class SourceZoneStatisticsSchema(BaseModel):
    """Wire representation of a :class:`~analytics.SourceZoneStatistics`."""

    model_config = ConfigDict(frozen=True)

    source: str
    event_count: int
    visitor_count: int
    purchase_count: int

    @classmethod
    def from_domain(
        cls, stats: SourceZoneStatistics
    ) -> "SourceZoneStatisticsSchema":
        return cls(
            source=stats.source,
            event_count=stats.event_count,
            visitor_count=stats.visitor_count,
            purchase_count=stats.purchase_count,
        )


class ZoneStatisticsSchema(BaseModel):
    """Wire representation of a :class:`~analytics.ZoneStatistics`."""

    model_config = ConfigDict(frozen=True)

    zone: str
    event_count: int
    visitor_count: int
    purchase_count: int
    utilization: float
    utilization_percentage: float
    per_source: list[SourceZoneStatisticsSchema]

    @classmethod
    def from_domain(cls, stats: ZoneStatistics) -> "ZoneStatisticsSchema":
        return cls(
            zone=stats.zone,
            event_count=stats.event_count,
            visitor_count=stats.visitor_count,
            purchase_count=stats.purchase_count,
            utilization=stats.utilization,
            utilization_percentage=stats.utilization_percentage,
            per_source=[
                SourceZoneStatisticsSchema.from_domain(s) for s in stats.per_source
            ],
        )


class ZoneReportSchema(BaseModel):
    """Wire representation of a :class:`~analytics.ZoneReport`."""

    model_config = ConfigDict(frozen=True)

    window: AnalyticsWindowSchema
    considered_events: int
    zoned_events: int
    zones: list[ZoneStatisticsSchema]
    zone_names: list[str]
    busiest_zone: str | None
    is_empty: bool

    @classmethod
    def from_domain(cls, report: ZoneReport) -> "ZoneReportSchema":
        busiest = report.busiest_zone
        return cls(
            window=AnalyticsWindowSchema.from_domain(report.window),
            considered_events=report.considered_events,
            zoned_events=report.zoned_events,
            zones=[ZoneStatisticsSchema.from_domain(z) for z in report.zones],
            zone_names=list(report.zone_names),
            busiest_zone=busiest.zone if busiest is not None else None,
            is_empty=report.is_empty,
        )


# ── Realtime ────────────────────────────────────────────────────────────────
class RealtimeSnapshotSchema(BaseModel):
    """Wire representation of a :class:`~analytics.RealtimeSnapshot`."""

    model_config = ConfigDict(frozen=True)

    captured_at: datetime
    window: AnalyticsWindowSchema
    processed_events: int
    considered_events: int
    last_event_timestamp: datetime | None
    uptime_seconds: float
    events_per_second: float
    visitor_count: int
    purchase_count: int
    exit_count: int
    conversion_rate: float
    conversion_percentage: float
    zone_count: int
    busiest_zone: str | None
    is_empty: bool
    conversion: ConversionReportSchema
    zones: ZoneReportSchema
    dwell: DwellTimeReportSchema

    @classmethod
    def from_domain(cls, snapshot: RealtimeSnapshot) -> "RealtimeSnapshotSchema":
        busiest = snapshot.busiest_zone
        return cls(
            captured_at=snapshot.captured_at,
            window=AnalyticsWindowSchema.from_domain(snapshot.window),
            processed_events=snapshot.processed_events,
            considered_events=snapshot.considered_events,
            last_event_timestamp=snapshot.last_event_timestamp,
            uptime_seconds=snapshot.uptime_seconds,
            events_per_second=snapshot.events_per_second,
            visitor_count=snapshot.visitor_count,
            purchase_count=snapshot.purchase_count,
            exit_count=snapshot.exit_count,
            conversion_rate=snapshot.conversion_rate,
            conversion_percentage=snapshot.conversion_percentage,
            zone_count=snapshot.zone_count,
            busiest_zone=busiest.zone if busiest is not None else None,
            is_empty=snapshot.is_empty,
            conversion=ConversionReportSchema.from_domain(snapshot.conversion),
            zones=ZoneReportSchema.from_domain(snapshot.zones),
            dwell=DwellTimeReportSchema.from_domain(snapshot.dwell),
        )


__all__ = [
    "ConversionReportSchema",
    "PercentileSchema",
    "SourceDwellTimeSchema",
    "DwellTimeReportSchema",
    "HeatmapGridSchema",
    "HeatmapReportSchema",
    "SourceZoneStatisticsSchema",
    "ZoneStatisticsSchema",
    "ZoneReportSchema",
    "RealtimeSnapshotSchema",
]
