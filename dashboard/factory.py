"""
dashboard/factory.py
--------------------
Composition helper for the Dashboard Layer.

This is the single place that turns the Analytics Engine into a wired,
ready-to-use dashboard, while every caller keeps depending only on the
``Dashboard`` abstraction (Dependency Inversion). Nothing here leaks a concrete
implementation to the caller: the builders return the ``Dashboard`` abstraction,
never ``DashboardService``.

Two entry points are provided:

* :func:`build_dashboard` — the common case: hand it the analytics ``AnalyticsEngine``
  façade (and, optionally, a live ``RealtimeAnalytics`` engine) and it extracts
  the analytics abstractions and wires the dashboard.
* :func:`build_dashboard_from_ports` — the explicit case: hand it the individual
  analytics abstractions directly, for a composition root that assembles them
  itself.

Both consume analytics purely through its public abstractions; the Dashboard
Layer never sees an ``EventRepository``, a storage backend, or SQL.
"""

from __future__ import annotations

from typing import Optional

from analytics import (
    AnalyticsEngine,
    ConversionAnalytics,
    DwellTimeAnalytics,
    HeatmapAnalytics,
    RealtimeAnalytics,
    ZoneAnalytics,
)

from dashboard.config import DashboardConfig
from dashboard.dashboard_service import DashboardService
from dashboard.ports.dashboard import Dashboard
from dashboard.ports.errors import DashboardConfigurationError


def build_dashboard(
    engine: AnalyticsEngine,
    *,
    realtime: Optional[RealtimeAnalytics] = None,
    config: Optional[DashboardConfig] = None,
) -> Dashboard:
    """
    Build a :class:`Dashboard` over an :class:`AnalyticsEngine`.

    The engine's already-wired analytics abstractions (``conversion``,
    ``heatmap``, ``dwell_time``, ``zone``) are extracted and handed to the
    dashboard, so the dashboard reads exactly what the batch analytics readers
    read — no duplicated calculations, no storage access.

    Args:
        engine: The Analytics Engine façade to aggregate (the analytics
            abstraction bundle).
        realtime: Optional live analytics engine (built via
            ``engine.realtime(bus)`` at the composition root) to power the
            realtime section. When ``None``, the realtime section is absent.
        config: Dashboard configuration. Defaults to an all-defaults
            :class:`DashboardConfig`.

    Returns:
        A ready-to-use ``Dashboard`` (the abstraction). The concrete
        implementation is an internal detail the caller never names.

    Raises:
        DashboardConfigurationError: ``engine`` is not an ``AnalyticsEngine``,
            or the wiring is otherwise invalid.
    """
    if not isinstance(engine, AnalyticsEngine):
        raise DashboardConfigurationError("engine must be an AnalyticsEngine")
    return build_dashboard_from_ports(
        conversion=engine.conversion,
        heatmap=engine.heatmap,
        dwell_time=engine.dwell_time,
        zone=engine.zone,
        realtime=realtime,
        config=config,
    )


def build_dashboard_from_ports(
    *,
    conversion: ConversionAnalytics,
    heatmap: HeatmapAnalytics,
    dwell_time: DwellTimeAnalytics,
    zone: ZoneAnalytics,
    realtime: Optional[RealtimeAnalytics] = None,
    config: Optional[DashboardConfig] = None,
) -> Dashboard:
    """
    Build a :class:`Dashboard` from the individual analytics abstractions.

    Use this when the composition root holds the analytics readers directly
    rather than the :class:`AnalyticsEngine` façade.

    Args:
        conversion: The conversion-rate analytics reader (abstraction).
        heatmap: The movement-heatmap analytics reader (abstraction).
        dwell_time: The dwell-time analytics reader (abstraction).
        zone: The per-zone analytics reader (abstraction).
        realtime: Optional live analytics engine (abstraction). When ``None``,
            the realtime section is absent.
        config: Dashboard configuration. Defaults to an all-defaults
            :class:`DashboardConfig`.

    Returns:
        A ready-to-use ``Dashboard`` (the abstraction).

    Raises:
        DashboardConfigurationError: A collaborator is missing or is not the
            expected analytics abstraction.
    """
    return DashboardService(
        conversion,
        heatmap,
        dwell_time,
        zone,
        realtime=realtime,
        config=config,
    )


__all__ = ["build_dashboard", "build_dashboard_from_ports"]
