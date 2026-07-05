"""
api/schemas/dashboard.py
------------------------
Response schema for the Dashboard endpoint.

Mirrors :class:`~dashboard.DashboardSnapshot`, reusing the analytics schemas for
its composed reports. Component health is projected onto the string values of
:class:`~dashboard.ComponentStatus`.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from dashboard import ComponentStatus, DashboardSnapshot

from api.schemas.analytics import (
    ConversionReportSchema,
    DwellTimeReportSchema,
    HeatmapReportSchema,
    RealtimeSnapshotSchema,
    ZoneReportSchema,
)
from api.schemas.common import AnalyticsWindowSchema


class DashboardSnapshotSchema(BaseModel):
    """Wire representation of a :class:`~dashboard.DashboardSnapshot`."""

    model_config = ConfigDict(frozen=True)

    generated_at: datetime
    window: AnalyticsWindowSchema
    refresh_interval_seconds: float
    system_status: ComponentStatus
    storage_status: ComponentStatus
    analytics_status: ComponentStatus
    available_sections: list[str]
    is_operational: bool
    conversion: ConversionReportSchema | None = Field(default=None)
    heatmap: HeatmapReportSchema | None = Field(default=None)
    dwell_time: DwellTimeReportSchema | None = Field(default=None)
    zones: ZoneReportSchema | None = Field(default=None)
    realtime: RealtimeSnapshotSchema | None = Field(default=None)

    @classmethod
    def from_domain(cls, snapshot: DashboardSnapshot) -> "DashboardSnapshotSchema":
        return cls(
            generated_at=snapshot.generated_at,
            window=AnalyticsWindowSchema.from_domain(snapshot.window),
            refresh_interval_seconds=snapshot.refresh_interval_seconds,
            system_status=snapshot.system_status,
            storage_status=snapshot.storage_status,
            analytics_status=snapshot.analytics_status,
            available_sections=[s.value for s in snapshot.available_sections],
            is_operational=snapshot.is_operational,
            conversion=(
                ConversionReportSchema.from_domain(snapshot.conversion)
                if snapshot.conversion is not None
                else None
            ),
            heatmap=(
                HeatmapReportSchema.from_domain(snapshot.heatmap)
                if snapshot.heatmap is not None
                else None
            ),
            dwell_time=(
                DwellTimeReportSchema.from_domain(snapshot.dwell_time)
                if snapshot.dwell_time is not None
                else None
            ),
            zones=(
                ZoneReportSchema.from_domain(snapshot.zones)
                if snapshot.zones is not None
                else None
            ),
            realtime=(
                RealtimeSnapshotSchema.from_domain(snapshot.realtime)
                if snapshot.realtime is not None
                else None
            ),
        )


__all__ = ["DashboardSnapshotSchema"]
