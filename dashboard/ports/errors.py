"""
dashboard/ports/errors.py
--------------------------
Domain-level dashboard exception hierarchy.

The Dashboard Layer (PLATFORM_ARCHITECTURE §1.6 "UI Layer") is a presentation
layer that aggregates the Analytics Engine's read-only metrics into a single
view. It reads **exclusively** through the analytics abstractions
(``ConversionAnalytics`` / ``HeatmapAnalytics`` / ``DwellTimeAnalytics`` /
``ZoneAnalytics`` / ``RealtimeAnalytics``); it never touches an
``EventRepository``, a storage backend, a driver, or SQL. Analytics failures
surface as ``analytics.ports.errors.AnalyticsError``; the Dashboard Layer
translates those at its boundary into this hierarchy so that consumers of the
dashboard (a future Web UI / REST API) depend on *dashboard* errors, never on
analytics/storage/driver errors.

This mirrors the way the Analytics Engine translates storage errors into its own
domain hierarchy (see ``analytics.ports.errors``) and keeps the dependency
direction pointing inward.

Hierarchy::

    DashboardError                 (base — all dashboard failures)
    ├── DashboardConfigurationError (invalid dashboard wiring / configuration)
    └── DashboardDataError         (gathering analytics for the view failed)
"""

from __future__ import annotations


class DashboardError(Exception):
    """Base class for every failure raised by the Dashboard Layer."""


class DashboardConfigurationError(DashboardError):
    """
    Invalid or unusable dashboard configuration / wiring.

    Raised when the dashboard is constructed with a missing collaborator, a
    collaborator that is not the expected analytics abstraction, or an invalid
    :class:`~dashboard.factory.DashboardConfig` value. It is a
    ``DashboardError`` so a composition root can catch every dashboard failure
    with one ``except``.
    """


class DashboardDataError(DashboardError):
    """
    Gathering the analytics required for a dashboard view failed.

    Raised when an underlying analytics reader raises an ``AnalyticsError``
    (for example a ``DataAccessError`` while reading events through the
    repository) and the dashboard is configured to fail rather than degrade
    gracefully. The original analytics error is preserved as the ``__cause__``
    so callers can inspect it without importing the analytics or storage error
    types.
    """


__all__ = [
    "DashboardError",
    "DashboardConfigurationError",
    "DashboardDataError",
]
