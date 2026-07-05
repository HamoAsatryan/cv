"""
api/routers/analytics.py
------------------------
The Analytics endpoints: conversion, dwell time, heatmap, zones, and the live
realtime snapshot.

Each handler delegates directly to the corresponding
:class:`~analytics.AnalyticsEngine` reader (or the live
:class:`~analytics.RealtimeAnalytics` engine) exposed by the platform. The
router computes no metric itself; it translates the request into the platform's
domain terms and projects the returned report onto JSON.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from dashboard import DEFAULT_HEATMAP_GRID

from api.dependencies import AnalyticsDep, RealtimeDep
from api.models.params import DwellParams, HeatmapParams, WindowParams
from api.schemas.analytics import (
    ConversionReportSchema,
    DwellTimeReportSchema,
    HeatmapReportSchema,
    RealtimeSnapshotSchema,
    ZoneReportSchema,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get(
    "/conversion",
    response_model=ConversionReportSchema,
    summary="Conversion-rate report",
)
def get_conversion(
    analytics: AnalyticsDep,
    params: Annotated[WindowParams, Query()],
) -> ConversionReportSchema:
    """Return the conversion-rate report over the requested window."""
    report = analytics.conversion.conversion_rate(params.to_window())
    return ConversionReportSchema.from_domain(report)


@router.get(
    "/dwell",
    response_model=DwellTimeReportSchema,
    summary="Dwell-time report",
)
def get_dwell(
    analytics: AnalyticsDep,
    params: Annotated[DwellParams, Query()],
) -> DwellTimeReportSchema:
    """Return the dwell-time report over the requested window."""
    report = analytics.dwell_time.dwell_time(
        params.to_window(),
        event_types=tuple(params.event_type) or None,
        percentiles=tuple(params.percentile) or None,
    )
    return DwellTimeReportSchema.from_domain(report)


@router.get(
    "/heatmap",
    response_model=HeatmapReportSchema,
    summary="Movement-heatmap report",
)
def get_heatmap(
    analytics: AnalyticsDep,
    params: Annotated[HeatmapParams, Query()],
) -> HeatmapReportSchema:
    """Return the movement heatmap over the requested window and grid."""
    grid = params.to_grid(DEFAULT_HEATMAP_GRID)
    report = analytics.heatmap.movement_heatmap(
        grid,
        params.to_window(),
        event_types=tuple(params.event_type) or None,
    )
    return HeatmapReportSchema.from_domain(report)


@router.get(
    "/zones",
    response_model=ZoneReportSchema,
    summary="Per-zone statistics report",
)
def get_zones(
    analytics: AnalyticsDep,
    params: Annotated[WindowParams, Query()],
) -> ZoneReportSchema:
    """Return per-zone statistics over the requested window."""
    report = analytics.zone.zone_report(params.to_window())
    return ZoneReportSchema.from_domain(report)


@router.get(
    "/realtime",
    response_model=RealtimeSnapshotSchema,
    summary="Live realtime analytics snapshot",
    description=(
        "Return the live realtime-analytics snapshot. Requires the realtime "
        "subsystem to be enabled (503 otherwise)."
    ),
)
def get_realtime(
    realtime: RealtimeDep,
    params: Annotated[WindowParams, Query()],
) -> RealtimeSnapshotSchema:
    """Return the live realtime snapshot over the requested window."""
    snapshot = realtime.snapshot(params.to_window())
    return RealtimeSnapshotSchema.from_domain(snapshot)


__all__ = ["router"]
