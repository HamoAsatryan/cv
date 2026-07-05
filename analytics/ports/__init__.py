"""
analytics.ports
---------------
The stable core of the Analytics Engine: the analytics abstractions
(``ConversionAnalytics``, ``HeatmapAnalytics``, ``DwellTimeAnalytics``,
``ZoneAnalytics``, ``RealtimeAnalytics``), their value objects
(``AnalyticsWindow``, ``ConversionReport``, ``HeatmapGrid`` / ``HeatmapReport``,
``DwellTimeReport`` / ``SourceDwellTime``, ``ZoneReport`` / ``ZoneStatistics`` /
``SourceZoneStatistics``, ``RealtimeSnapshot``), and the analytics error
hierarchy.

This package depends only on the domain (``Event`` / ``EventType`` via the
implementations) and defines the seams that analytics consumers — the future
Business Logic Layer (PLATFORM_ARCHITECTURE §1.5) — program against. It contains
no storage, database, or backend code; the dependency direction points inward.
"""

from __future__ import annotations

from analytics.ports.conversion import ConversionAnalytics, ConversionReport
from analytics.ports.dwell_time import (
    DEFAULT_PERCENTILES,
    DwellTimeAnalytics,
    DwellTimeReport,
    SourceDwellTime,
)
from analytics.ports.errors import AnalyticsError, DataAccessError
from analytics.ports.heatmap import (
    HeatmapAnalytics,
    HeatmapGrid,
    HeatmapReport,
)
from analytics.ports.realtime import RealtimeAnalytics, RealtimeSnapshot
from analytics.ports.window import AnalyticsWindow
from analytics.ports.zone import (
    SourceZoneStatistics,
    ZoneAnalytics,
    ZoneReport,
    ZoneStatistics,
)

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
]
