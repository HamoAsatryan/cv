"""
analytics
---------
Public facade for the Analytics Engine (PLATFORM_ARCHITECTURE §1.4 "Analytics
Layer"; IMPLEMENTATION_PLAN_V2 Milestone 4).

The Analytics Engine derives business insights from the events persisted by the
Storage System. It is a Clean Architecture layer that reads **exclusively**
through the ``EventRepository`` abstraction (STORAGE_SYSTEM_DESIGN.md §7, §24.9):
it never touches a concrete backend, a driver, or SQL, so it works unchanged
against any storage backend and the Storage System stays free of any analytics
dependency (the dependency direction points inward).

Delivered so far:

* the analytics *abstractions* — the ``ConversionAnalytics``,
  ``HeatmapAnalytics``, ``DwellTimeAnalytics`` and ``ZoneAnalytics`` ports with
  their value objects (``AnalyticsWindow``, ``ConversionReport``,
  ``HeatmapGrid``, ``HeatmapReport``, ``DwellTimeReport``, ``SourceDwellTime``,
  ``ZoneReport``, ``ZoneStatistics``, ``SourceZoneStatistics``) and error
  hierarchy;
* the *readers* — ``EventConversionAnalytics``, which computes the retail
  conversion rate (purchases / visitors) from cheap aggregate ``count``
  queries; ``EventHeatmapAnalytics``, which builds a 2D movement heatmap by
  lazily streaming events' positional data into a fixed-size grid;
  ``EventDwellTimeAnalytics``, which summarises dwell-time durations (average,
  median, min, max, percentiles, per-source) by lazily streaming events; and
  ``EventZoneAnalytics``, which summarises per-zone activity (event / visitor /
  purchase counts, utilization share, per-source breakdown) by lazily streaming
  events;
* the *reader* ``EventRealtimeAnalytics``, which maintains a live,
  continuously-updated view of these metrics by subscribing to an ``EventBus``
  and exposing immutable ``RealtimeSnapshot`` value objects that *reuse* the
  conversion / zone / dwell-time calculations rather than duplicating them;
* the *composition* helpers — ``build_conversion_analytics``,
  ``build_heatmap_analytics``, ``build_dwell_time_analytics``,
  ``build_zone_analytics``, ``build_realtime_analytics`` and the
  ``AnalyticsEngine`` façade that bundle analytics over one repository (with a
  ``realtime`` method to attach a live engine to an ``EventBus``).

The Analytics Engine is complete: realtime analytics attaches as an additional
``EventRepository`` reader (for bootstrap) and an ``EventBus`` subscriber, with
no change to callers or to the Storage System.

Consumers (the future Business Logic Layer) depend on the analytics
abstractions, never on a concrete implementation.
"""

from __future__ import annotations

from analytics.conversion import EventConversionAnalytics
from analytics.dwell_time import EventDwellTimeAnalytics
from analytics.factory import (
    AnalyticsEngine,
    build_conversion_analytics,
    build_dwell_time_analytics,
    build_heatmap_analytics,
    build_realtime_analytics,
    build_zone_analytics,
)
from analytics.heatmap import EventHeatmapAnalytics
from analytics.ports import (
    DEFAULT_PERCENTILES,
    AnalyticsError,
    AnalyticsWindow,
    ConversionAnalytics,
    ConversionReport,
    DataAccessError,
    DwellTimeAnalytics,
    DwellTimeReport,
    HeatmapAnalytics,
    HeatmapGrid,
    HeatmapReport,
    RealtimeAnalytics,
    RealtimeSnapshot,
    SourceDwellTime,
    SourceZoneStatistics,
    ZoneAnalytics,
    ZoneReport,
    ZoneStatistics,
)
from analytics.realtime import (
    EventRealtimeAnalytics,
    default_realtime_event_types,
)
from analytics.zone import EventZoneAnalytics

__all__ = [
    "AnalyticsError",
    "DataAccessError",
    "AnalyticsWindow",
    "ConversionAnalytics",
    "ConversionReport",
    "HeatmapAnalytics",
    "HeatmapGrid",
    "HeatmapReport",
    "DwellTimeAnalytics",
    "DwellTimeReport",
    "SourceDwellTime",
    "DEFAULT_PERCENTILES",
    "ZoneAnalytics",
    "ZoneReport",
    "ZoneStatistics",
    "SourceZoneStatistics",
    "RealtimeAnalytics",
    "RealtimeSnapshot",
    "EventConversionAnalytics",
    "EventHeatmapAnalytics",
    "EventDwellTimeAnalytics",
    "EventZoneAnalytics",
    "EventRealtimeAnalytics",
    "default_realtime_event_types",
    "AnalyticsEngine",
    "build_conversion_analytics",
    "build_heatmap_analytics",
    "build_dwell_time_analytics",
    "build_zone_analytics",
    "build_realtime_analytics",
]
