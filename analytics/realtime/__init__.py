"""
analytics.realtime
------------------
Realtime analytics — the final milestone of the Analytics Engine.

Exposes :class:`EventRealtimeAnalytics`, the concrete ``RealtimeAnalytics``
implementation that maintains a live, continuously-updated view of the platform
metrics by subscribing to an ``EventBus`` and exposing immutable snapshots. It
*reuses* the delivered analytics readers (conversion / zone / dwell time) to
compute each snapshot's metrics instead of duplicating their calculations, and
it depends only on the ``EventBus`` and ``EventRepository`` abstractions plus the
domain event vocabulary — never on a concrete storage backend, SQL, or the
storage bridge internals.
"""

from __future__ import annotations

from analytics.realtime.event_realtime_analytics import (
    EventRealtimeAnalytics,
    default_realtime_event_types,
)

__all__ = ["EventRealtimeAnalytics", "default_realtime_event_types"]
