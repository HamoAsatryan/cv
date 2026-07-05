"""
analytics.dwell_time
--------------------
Dwell-time analytics — the third milestone of the Analytics Engine.

Exposes :class:`EventDwellTimeAnalytics`, the concrete ``DwellTimeAnalytics``
implementation that summarises dwell-time durations by reading persisted events
through the ``EventRepository`` abstraction. The package depends only on the
analytics ports, the storage *abstraction*, and the domain event vocabulary —
never on a concrete storage backend.
"""

from __future__ import annotations

from analytics.dwell_time.event_dwell_time_analytics import (
    EventDwellTimeAnalytics,
)

__all__ = ["EventDwellTimeAnalytics"]
