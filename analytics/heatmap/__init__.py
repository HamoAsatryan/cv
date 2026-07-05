"""
analytics.heatmap
-----------------
Movement-heatmap analytics — the second milestone of the Analytics Engine.

Exposes :class:`EventHeatmapAnalytics`, the concrete ``HeatmapAnalytics``
implementation that builds a 2D movement heatmap by reading persisted events
through the ``EventRepository`` abstraction. The package depends only on the
analytics ports, the storage *abstraction*, and the domain event vocabulary —
never on a concrete storage backend.
"""

from __future__ import annotations

from analytics.heatmap.event_heatmap_analytics import EventHeatmapAnalytics

__all__ = ["EventHeatmapAnalytics"]
