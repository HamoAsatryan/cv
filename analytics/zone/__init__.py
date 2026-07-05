"""
analytics.zone
--------------
Zone analytics — the fourth milestone of the Analytics Engine.

Exposes :class:`EventZoneAnalytics`, the concrete ``ZoneAnalytics``
implementation that summarises per-zone activity by reading persisted events
through the ``EventRepository`` abstraction. The package depends only on the
analytics ports, the storage *abstraction*, and the domain event vocabulary —
never on a concrete storage backend.
"""

from __future__ import annotations

from analytics.zone.event_zone_analytics import EventZoneAnalytics

__all__ = ["EventZoneAnalytics"]
