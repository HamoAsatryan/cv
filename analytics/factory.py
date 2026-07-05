"""
analytics/factory.py
--------------------
Composition helper for the Analytics Engine.

This is the single place that turns an ``EventRepository`` into a wired,
ready-to-use analytics component, while every caller keeps depending only on the
``ConversionAnalytics`` abstraction (Dependency Inversion). The Analytics Engine
consumes storage purely through the ``EventRepository`` port, so the same call
works regardless of which backend the repository is (SQLite / PostgreSQL /
ClickHouse / …).

Nothing here leaks a concrete implementation to the caller:
:func:`build_conversion_analytics` returns the ``ConversionAnalytics``
abstraction, never ``EventConversionAnalytics``.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Callable, Optional

from analytics.conversion.event_conversion_analytics import (
    EventConversionAnalytics,
)
from analytics.dwell_time.event_dwell_time_analytics import (
    EventDwellTimeAnalytics,
)
from analytics.heatmap.event_heatmap_analytics import EventHeatmapAnalytics
from analytics.ports.conversion import ConversionAnalytics
from analytics.ports.dwell_time import DwellTimeAnalytics
from analytics.ports.heatmap import HeatmapAnalytics
from analytics.ports.realtime import RealtimeAnalytics
from analytics.ports.zone import ZoneAnalytics
from analytics.realtime.event_realtime_analytics import (
    DEFAULT_MAX_EVENTS,
    EventRealtimeAnalytics,
)
from analytics.zone.event_zone_analytics import EventZoneAnalytics
from event import Event
from event_bus import EventBus
from event_types import EventType
from storage.ports.event_repository import EventRepository


def build_conversion_analytics(
    repository: EventRepository,
    *,
    entry_type: str = EventType.ENTRY,
    purchase_type: str = EventType.PURCHASE,
    exit_type: str = EventType.EXIT,
) -> ConversionAnalytics:
    """
    Build a :class:`ConversionAnalytics` reader over ``repository``.

    Args:
        repository: The event repository to read from (the abstraction).
        entry_type: Event-type value denoting a visitor entry.
        purchase_type: Event-type value denoting a purchase.
        exit_type: Event-type value denoting an exit.

    Returns:
        A ready-to-use ``ConversionAnalytics`` (the abstraction). The concrete
        backend is an internal detail the caller never names.
    """
    return EventConversionAnalytics(
        repository,
        entry_type=entry_type,
        purchase_type=purchase_type,
        exit_type=exit_type,
    )


def build_heatmap_analytics(
    repository: EventRepository,
    *,
    x_key: str = "x",
    y_key: str = "y",
) -> HeatmapAnalytics:
    """
    Build a :class:`HeatmapAnalytics` reader over ``repository``.

    Args:
        repository: The event repository to read from (the abstraction).
        x_key: The ``payload`` key holding a sample's x coordinate.
        y_key: The ``payload`` key holding a sample's y coordinate.

    Returns:
        A ready-to-use ``HeatmapAnalytics`` (the abstraction). The concrete
        backend is an internal detail the caller never names.
    """
    return EventHeatmapAnalytics(repository, x_key=x_key, y_key=y_key)


def build_dwell_time_analytics(
    repository: EventRepository,
    *,
    dwell_key: str = "cashier_seconds",
) -> DwellTimeAnalytics:
    """
    Build a :class:`DwellTimeAnalytics` reader over ``repository``.

    Args:
        repository: The event repository to read from (the abstraction).
        dwell_key: The ``payload`` key holding an event's dwell-time value in
            seconds.

    Returns:
        A ready-to-use ``DwellTimeAnalytics`` (the abstraction). The concrete
        backend is an internal detail the caller never names.
    """
    return EventDwellTimeAnalytics(repository, dwell_key=dwell_key)


def build_zone_analytics(
    repository: EventRepository,
    *,
    zone_key: str = "zone",
    visitor_key: str = "track_id",
    purchase_type: str = EventType.PURCHASE,
) -> ZoneAnalytics:
    """
    Build a :class:`ZoneAnalytics` reader over ``repository``.

    Args:
        repository: The event repository to read from (the abstraction).
        zone_key: The ``payload`` key holding an event's zone identity.
        visitor_key: The ``payload`` key holding an event's visitor identity,
            used for distinct-visitor counts.
        purchase_type: Event-type value denoting a purchase, used for per-zone
            purchase counts.

    Returns:
        A ready-to-use ``ZoneAnalytics`` (the abstraction). The concrete backend
        is an internal detail the caller never names.
    """
    return EventZoneAnalytics(
        repository,
        zone_key=zone_key,
        visitor_key=visitor_key,
        purchase_type=purchase_type,
    )


def build_realtime_analytics(
    bus: EventBus,
    *,
    repository: Optional[EventRepository] = None,
    event_types: Optional[Sequence[type[Event]]] = None,
    entry_type: str = EventType.ENTRY,
    purchase_type: str = EventType.PURCHASE,
    exit_type: str = EventType.EXIT,
    zone_key: str = "zone",
    visitor_key: str = "track_id",
    dwell_key: str = "cashier_seconds",
    clock: Callable[[], float] = time.monotonic,
    start: bool = False,
    max_events: Optional[int] = DEFAULT_MAX_EVENTS,
) -> RealtimeAnalytics:
    """
    Build a :class:`RealtimeAnalytics` engine over ``bus``.

    The realtime engine subscribes to the live ``EventBus`` and exposes immutable
    snapshots that reuse the delivered conversion / zone / dwell-time
    calculations. It never depends on a concrete storage backend: ``repository``
    is optional and used only for :meth:`RealtimeAnalytics.bootstrap` (and, being
    an ``EventRepository`` abstraction, works with any backend).

    Args:
        bus: The event bus to subscribe to (the abstraction).
        repository: Optional historical source for replay bootstrap.
        event_types: Concrete event types to subscribe to. Defaults to the
            platform's known CV event types.
        entry_type: Event-type value denoting a visitor entry.
        purchase_type: Event-type value denoting a purchase.
        exit_type: Event-type value denoting an exit.
        zone_key: ``payload`` key holding an event's zone identity.
        visitor_key: ``payload`` key holding an event's visitor identity.
        dwell_key: ``payload`` key holding an event's dwell-time value.
        clock: Monotonic seconds source (injectable for tests).
        start: Whether to start (subscribe to the bus) immediately.
        max_events: Bound on retained live events (a ring buffer) so memory
            stays bounded on a long-running stream. Defaults to
            :data:`~analytics.realtime.event_realtime_analytics.DEFAULT_MAX_EVENTS`;
            ``None`` disables the bound (not recommended in production).

    Returns:
        A ready-to-use ``RealtimeAnalytics`` (the abstraction). The concrete
        implementation is an internal detail the caller never names.
    """
    engine = EventRealtimeAnalytics(
        bus,
        repository=repository,
        event_types=event_types,
        entry_type=entry_type,
        purchase_type=purchase_type,
        exit_type=exit_type,
        zone_key=zone_key,
        visitor_key=visitor_key,
        dwell_key=dwell_key,
        clock=clock,
        max_events=max_events,
    )
    if start:
        engine.start()
    return engine


class AnalyticsEngine:
    """
    A thin façade bundling the Analytics Engine's metrics over one repository.

    Holds a single ``EventRepository`` and exposes each analytics capability as
    an abstraction. Delivered capabilities are conversion rate, the movement
    heatmap, dwell time, per-zone statistics, and — attached to a live
    ``EventBus`` via :meth:`realtime` — realtime analytics. All attach as
    readers over the *same* repository with no change to callers.

    The engine does not own the repository's lifecycle and never closes it.
    """

    def __init__(
        self,
        repository: EventRepository,
        *,
        conversion: Optional[ConversionAnalytics] = None,
        heatmap: Optional[HeatmapAnalytics] = None,
        dwell_time: Optional[DwellTimeAnalytics] = None,
        zone: Optional[ZoneAnalytics] = None,
    ) -> None:
        self._repository = repository
        self._conversion = conversion or build_conversion_analytics(repository)
        self._heatmap = heatmap or build_heatmap_analytics(repository)
        self._dwell_time = dwell_time or build_dwell_time_analytics(repository)
        self._zone = zone or build_zone_analytics(repository)

    @property
    def conversion(self) -> ConversionAnalytics:
        """The conversion-rate analytics reader."""
        return self._conversion

    @property
    def heatmap(self) -> HeatmapAnalytics:
        """The movement-heatmap analytics reader."""
        return self._heatmap

    @property
    def dwell_time(self) -> DwellTimeAnalytics:
        """The dwell-time analytics reader."""
        return self._dwell_time

    @property
    def zone(self) -> ZoneAnalytics:
        """The per-zone analytics reader."""
        return self._zone

    def realtime(
        self,
        bus: EventBus,
        *,
        event_types: Optional[Sequence[type[Event]]] = None,
        clock: Callable[[], float] = time.monotonic,
        start: bool = False,
        max_events: Optional[int] = DEFAULT_MAX_EVENTS,
    ) -> RealtimeAnalytics:
        """
        Build a :class:`RealtimeAnalytics` engine over ``bus``.

        The engine's repository is reused as the realtime engine's replay
        bootstrap source, so a live view can be seeded from the same history the
        batch readers see (``engine.realtime(bus).bootstrap()``). The realtime
        engine is created fresh on each call — the caller owns its lifecycle
        (``start`` / ``close``) — mirroring how the other readers are stateless
        over the shared repository.

        Args:
            bus: The live event bus the realtime engine subscribes to.
            event_types: Concrete event types to subscribe to. Defaults to the
                platform's known CV event types.
            clock: Monotonic seconds source (injectable for tests).
            start: Whether to start (subscribe to the bus) immediately.
            max_events: Bound on retained live events (a ring buffer) so memory
                stays bounded on a long-running stream. Defaults to
                :data:`~analytics.realtime.event_realtime_analytics.DEFAULT_MAX_EVENTS`.

        Returns:
            A ready-to-use ``RealtimeAnalytics`` (the abstraction).
        """
        return build_realtime_analytics(
            bus,
            repository=self._repository,
            event_types=event_types,
            clock=clock,
            start=start,
            max_events=max_events,
        )


__all__ = [
    "build_conversion_analytics",
    "build_heatmap_analytics",
    "build_dwell_time_analytics",
    "build_zone_analytics",
    "build_realtime_analytics",
    "AnalyticsEngine",
]
