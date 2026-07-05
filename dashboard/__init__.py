"""
dashboard
---------
Public facade for the Dashboard Layer (PLATFORM_ARCHITECTURE §1.6 "UI Layer",
the presentation layer of the platform).

The Dashboard Layer aggregates the Analytics Engine's read-only metrics into a
single immutable view. It is a Clean Architecture presentation layer that reads
**exclusively** through the analytics abstractions (``ConversionAnalytics``,
``HeatmapAnalytics``, ``DwellTimeAnalytics``, ``ZoneAnalytics`` and — when a live
event bus is wired — ``RealtimeAnalytics``): it never touches an
``EventRepository``, a storage backend, a driver, or SQL, and it computes no
metric of its own (it *reuses* the analytics reports verbatim). The dependency
direction points inward, so the Dashboard Layer works unchanged against any
storage backend and neither the Storage System nor the Analytics Engine gains a
dependency on it.

Delivered here:

* the dashboard *abstraction* — the ``Dashboard`` port, expressed purely in
  domain terms (``AnalyticsWindow`` + ``DashboardSection`` in,
  ``DashboardSnapshot`` out);
* the immutable *view models* — the aggregated ``DashboardSnapshot`` (conversion
  summary, movement heatmap, dwell-time summary, zone statistics, realtime
  snapshot, dashboard timestamp, and system / storage / analytics status), the
  ``ComponentStatus`` health enum, and the ``DashboardSection`` selector;
* the *reader* — ``DashboardService``, which queries the Analytics Engine,
  combines the results, and returns immutable ``DashboardSnapshot`` objects,
  supporting full snapshots, partial refreshes, a configurable refresh interval,
  historical windows, and source filtering;
* the *configuration* — the backend-neutral, immutable ``DashboardConfig``;
* the *composition* helpers — ``build_dashboard`` (over an ``AnalyticsEngine``)
  and ``build_dashboard_from_ports`` (over the individual analytics
  abstractions), which return the ``Dashboard`` abstraction;
* the dashboard *error* hierarchy (``DashboardError`` and subclasses).

Consumers (a future Web UI / REST API) depend on the ``Dashboard`` abstraction,
never on the concrete ``DashboardService``.
"""

from __future__ import annotations

from dashboard.config import (
    DEFAULT_HEATMAP_GRID,
    DEFAULT_REFRESH_INTERVAL_SECONDS,
    DashboardConfig,
)
from dashboard.dashboard_service import DashboardService
from dashboard.factory import build_dashboard, build_dashboard_from_ports
from dashboard.ports import (
    ALL_SECTIONS,
    CORE_SECTIONS,
    ComponentStatus,
    Dashboard,
    DashboardConfigurationError,
    DashboardDataError,
    DashboardError,
    DashboardSection,
    DashboardSnapshot,
    worst_status,
)

__all__ = [
    "Dashboard",
    "DashboardService",
    "DashboardSnapshot",
    "DashboardSection",
    "ComponentStatus",
    "worst_status",
    "CORE_SECTIONS",
    "ALL_SECTIONS",
    "DashboardConfig",
    "DEFAULT_HEATMAP_GRID",
    "DEFAULT_REFRESH_INTERVAL_SECONDS",
    "build_dashboard",
    "build_dashboard_from_ports",
    "DashboardError",
    "DashboardConfigurationError",
    "DashboardDataError",
]
