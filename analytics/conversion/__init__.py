"""
analytics.conversion
--------------------
Conversion-rate analytics — the first milestone of the Analytics Engine.

Exposes :class:`EventConversionAnalytics`, the concrete ``ConversionAnalytics``
implementation that computes the retail conversion rate by reading persisted
events through the ``EventRepository`` abstraction. The package depends only on
the analytics ports, the storage *abstraction*, and the domain event-type
vocabulary — never on a concrete storage backend.
"""

from __future__ import annotations

from analytics.conversion.event_conversion_analytics import (
    EventConversionAnalytics,
)

__all__ = ["EventConversionAnalytics"]
