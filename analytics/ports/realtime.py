"""
analytics/ports/realtime.py
---------------------------
The Realtime-Analytics *port* and its result value object — the final milestone
of the Analytics Engine.

Realtime analytics answers "what is happening *right now*?". Where the other
milestones (conversion, heatmap, dwell time, zone) compute a metric on demand
from the persisted history, the realtime layer maintains a *continuously updated*
live view of the same metrics as events flow across the ``EventBus``, and exposes
it as an immutable point-in-time :class:`RealtimeSnapshot` (PLATFORM_ARCHITECTURE
§1.4 "Analytics Layer", Future Evolution: "Add real-time analytics
capabilities"; STORAGE_SYSTEM_DESIGN.md §24.9 "read-model / projection hooks").

``RealtimeAnalytics`` is an abstraction (a Clean Architecture port): the future
Business Logic / UI layers depend on this interface, not on any concrete
implementation, and the interface is expressed purely in domain terms
(``AnalyticsWindow`` in, ``RealtimeSnapshot`` out) with no storage, query,
event-bus, or backend leakage in any signature.

The snapshot deliberately *composes the existing analytics value objects*
(``ConversionReport``, ``ZoneReport``, ``DwellTimeReport``) rather than inventing
parallel result types: the realtime layer reuses the delivered analytics
calculations instead of duplicating them, so a live conversion rate is the exact
same ``ConversionReport`` a batch computation would return.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Optional

from analytics.ports.conversion import ConversionReport
from analytics.ports.dwell_time import DwellTimeReport
from analytics.ports.window import AnalyticsWindow
from analytics.ports.zone import ZoneReport, ZoneStatistics


@dataclass(frozen=True, slots=True)
class RealtimeSnapshot:
    """
    Immutable point-in-time view of the live analytics state.

    A snapshot bundles the realtime engine's operational counters (throughput,
    processed count, last-seen event time) with the *reused* analytics reports
    (conversion, zones, dwell time) computed over the events observed so far,
    restricted to :attr:`window`. It is a value object: taking a snapshot never
    mutates the engine, and the returned object never changes afterwards, so it
    can be safely handed to another thread, cached, or compared.

    Attributes:
        captured_at: UTC wall-clock time the snapshot was produced.
        window: The :class:`AnalyticsWindow` the reports were computed over.
            ``AnalyticsWindow()`` (the default) means "all live events".
        processed_events: Total events ingested since the engine last
            :meth:`RealtimeAnalytics.reset` (lifetime counter; window-independent).
        considered_events: Events matching ``window`` that fed the reports below.
            Never exceeds ``processed_events``.
        last_event_timestamp: ``timestamp`` of the most recently processed event
            (arrival order), or ``None`` if no event has been processed.
        uptime_seconds: Seconds the engine has been accumulating since the last
            reset (used as the throughput denominator).
        events_per_second: Live event throughput
            (``processed_events / uptime_seconds``; ``0.0`` before any elapsed
            time).
        conversion: Live :class:`ConversionReport` (visitors / purchases / exits
            / rate) over ``window`` — the reused conversion calculation.
        zones: Live :class:`ZoneReport` (per-zone counters) over ``window`` — the
            reused zone calculation.
        dwell: Live :class:`DwellTimeReport` (dwell statistics) over ``window`` —
            the reused dwell-time calculation.

    Raises:
        ValueError: A counter is negative or non-finite, ``considered_events``
            exceeds ``processed_events``, a report's window disagrees with
            ``window``, or the reports disagree on how many events they
            considered.
    """

    captured_at: datetime
    window: AnalyticsWindow
    processed_events: int
    considered_events: int
    last_event_timestamp: Optional[datetime]
    uptime_seconds: float
    events_per_second: float
    conversion: ConversionReport
    zones: ZoneReport
    dwell: DwellTimeReport

    def __post_init__(self) -> None:
        object.__setattr__(self, "uptime_seconds", float(self.uptime_seconds))
        object.__setattr__(
            self, "events_per_second", float(self.events_per_second)
        )

        if self.processed_events < 0:
            raise ValueError("processed_events must be non-negative")
        if self.considered_events < 0:
            raise ValueError("considered_events must be non-negative")
        if self.considered_events > self.processed_events:
            raise ValueError(
                "considered_events cannot exceed processed_events"
            )
        for name, value in (
            ("uptime_seconds", self.uptime_seconds),
            ("events_per_second", self.events_per_second),
        ):
            if value < 0:
                raise ValueError(f"{name} must be non-negative")
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite")

        if self.conversion.window != self.window:
            raise ValueError("conversion report window must match snapshot window")
        if self.zones.window != self.window:
            raise ValueError("zones report window must match snapshot window")
        if self.dwell.window != self.window:
            raise ValueError("dwell report window must match snapshot window")

        # The zone and dwell readers both scan every windowed event, so their
        # "considered" totals must agree with each other and with the snapshot.
        if self.zones.considered_events != self.considered_events:
            raise ValueError(
                "zones considered_events must equal snapshot considered_events"
            )
        if self.dwell.considered_events != self.considered_events:
            raise ValueError(
                "dwell considered_events must equal snapshot considered_events"
            )

    # ── Live metric convenience accessors (delegate to the reused reports) ──
    @property
    def visitor_count(self) -> int:
        """Live visitor (entry) count within the window."""
        return self.conversion.visitors

    @property
    def purchase_count(self) -> int:
        """Live purchase count within the window."""
        return self.conversion.purchases

    @property
    def exit_count(self) -> int:
        """Live exit count within the window."""
        return self.conversion.exits

    @property
    def conversion_rate(self) -> float:
        """Live conversion rate (``purchases / visitors``) within the window."""
        return self.conversion.conversion_rate

    @property
    def conversion_percentage(self) -> float:
        """Live conversion rate expressed as a percentage."""
        return self.conversion.conversion_percentage

    @property
    def zone_count(self) -> int:
        """Number of zones that saw at least one event within the window."""
        return len(self.zones.zones)

    @property
    def busiest_zone(self) -> Optional[ZoneStatistics]:
        """The zone with the most events, or ``None`` if none were seen."""
        return self.zones.busiest_zone

    @property
    def is_empty(self) -> bool:
        """Whether no event fell within the window."""
        return self.considered_events == 0


class RealtimeAnalytics(ABC):
    """
    Abstract, backend-neutral realtime-analytics port.

    A realtime engine subscribes to a live event stream, maintains an
    incrementally-updated view of the analytics metrics, and exposes it as an
    immutable :class:`RealtimeSnapshot`.

    Behavioral contract (must hold for every implementation):

    * **Live** — the engine reflects every event delivered to it after
      :meth:`start`, without a caller re-scanning history.
    * **Immutable snapshots** — :meth:`snapshot` returns a value object that
      never changes and reflects a consistent instant of the live state.
    * **Reset** — :meth:`reset` returns the engine to its just-started, empty
      state without needing to be recreated.
    * **Replay bootstrap** — :meth:`bootstrap` seeds the live state from a
      historical source so the engine can start "warm".
    * **Graceful lifecycle** — :meth:`start` / :meth:`close` are idempotent and
      support the context-manager protocol; closing detaches from the stream.
    * **Thread safety** — ingestion (concurrent publishers) and :meth:`snapshot`
      reads are safe to call from multiple threads with no data races.
    * **Backend neutrality** — inputs and outputs are domain value objects only
      (``AnalyticsWindow`` / ``RealtimeSnapshot``); no storage, query, or
      event-bus types appear in any signature.
    * **Domain-typed failures** — data-access problems (e.g. during bootstrap)
      are raised from ``analytics.ports.errors``, never as raw storage or driver
      exceptions.
    """

    @abstractmethod
    def start(self) -> "RealtimeAnalytics":
        """
        Begin consuming the live event stream.

        Idempotent: a second call while already running is a no-op. Returns
        ``self`` so it can be used inline.

        Raises:
            RuntimeError: The engine has already been closed.
        """
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        """
        Stop consuming the live event stream and release resources.

        Idempotent and safe to call more than once. The live state remains
        readable via :meth:`snapshot` after close; only ingestion stops.
        """
        raise NotImplementedError

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """Whether the engine is started and not yet closed."""
        raise NotImplementedError

    @abstractmethod
    def snapshot(
        self, window: AnalyticsWindow | None = None
    ) -> RealtimeSnapshot:
        """
        Produce an immutable snapshot of the current live state.

        Args:
            window: Time-range and source selection restricting the reports.
                ``None`` (the default) means every event observed so far,
                equivalent to ``AnalyticsWindow()``.

        Returns:
            A :class:`RealtimeSnapshot` consistent as of the moment it was taken.
        """
        raise NotImplementedError

    @abstractmethod
    def reset(self) -> None:
        """
        Discard all accumulated live state and restart accumulation.

        Ingestion (bus subscription) is unaffected; only the observed events and
        counters are cleared, as if the engine had just been started.
        """
        raise NotImplementedError

    @abstractmethod
    def bootstrap(self, window: AnalyticsWindow | None = None) -> int:
        """
        Seed the live state by replaying historical events.

        Reads persisted events from the engine's configured historical source
        and ingests them into the live state, so the engine can start warm
        rather than empty.

        Args:
            window: Restricts which historical events are replayed. ``None``
                (the default) replays everything.

        Returns:
            The number of historical events ingested.

        Raises:
            RuntimeError: No historical source was configured for the engine.
            DataAccessError: Reading the historical events failed.
        """
        raise NotImplementedError

    # Context-manager lifecycle (start → use → close). Concrete by default so
    # every implementation gets deterministic wiring without re-implementing it.
    def __enter__(self) -> "RealtimeAnalytics":
        return self.start()

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()


__all__ = ["RealtimeAnalytics", "RealtimeSnapshot"]
