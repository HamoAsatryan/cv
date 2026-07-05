"""
analytics/ports/zone.py
-----------------------
The Zone analytics *port* and its result value objects — the fourth milestone of
the Analytics Engine.

Zone analytics answers "how is each monitored area used?" by grouping events by
the zone they occurred in and summarising, per zone, how many events happened,
how many distinct visitors were seen, how many purchases occurred, how heavily
the zone was used relative to the others (utilization), and the same breakdown
per event source (PLATFORM_ARCHITECTURE §1.4 "Analytics Layer"; it is the
spatial-aggregate counterpart to the movement heatmap, which bins raw
coordinates rather than named zones).

``ZoneAnalytics`` is an abstraction (a Clean Architecture port): the future
Business Logic / UI layers depend on this interface, not on any concrete
implementation, and the interface is expressed purely in domain terms
(``AnalyticsWindow`` in, ``ZoneReport`` out) with no storage, query, or backend
leakage. The concrete implementation reads events exclusively through the
``EventRepository`` abstraction (see ``analytics.zone.event_zone_analytics``).

The value objects are deliberately pure Python (immutable dataclasses of plain
ints/floats and nested tuples): this keeps the abstraction free of any array or
statistics library in its signatures and guarantees the returned result is
truly immutable and hashable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass

from analytics.ports.window import AnalyticsWindow

# Tolerance for the internal consistency checks of the value objects. The
# derived ``utilization`` fraction is a ratio of exact integer counts, so the
# residual float error is tiny; this absolute floor plus a relative term
# (applied at the call sites) absorbs it.
_TOL = 1e-9


def _consistent(actual: float, expected: float) -> bool:
    """Whether ``actual`` equals ``expected`` within a float tolerance."""
    return abs(actual - expected) <= _TOL + 1e-9 * abs(expected)


@dataclass(frozen=True, slots=True)
class SourceZoneStatistics:
    """
    Immutable per-source breakdown of a single zone's activity.

    One of these is produced for every event ``source`` that contributed at
    least one event to the owning zone, so callers can attribute a zone's usage
    to each camera / producer without a second query.

    Attributes:
        source: Producer identity the statistics belong to (e.g.
            ``indoor_camera``).
        event_count: Number of events this source contributed to the zone.
        visitor_count: Number of *distinct* visitors this source observed in the
            zone (``0`` when events carry no usable visitor identity).
        purchase_count: Number of purchase events this source contributed to the
            zone.

    Raises:
        ValueError: ``source`` is empty, a count is negative, or a sub-count
            (visitors / purchases) exceeds ``event_count``.
    """

    source: str
    event_count: int
    visitor_count: int
    purchase_count: int

    def __post_init__(self) -> None:
        if not self.source:
            raise ValueError("source must be a non-empty string")
        for name, value in (
            ("event_count", self.event_count),
            ("visitor_count", self.visitor_count),
            ("purchase_count", self.purchase_count),
        ):
            if value < 0:
                raise ValueError(f"{name} must be non-negative")
        if self.visitor_count > self.event_count:
            raise ValueError("visitor_count cannot exceed event_count")
        if self.purchase_count > self.event_count:
            raise ValueError("purchase_count cannot exceed event_count")


@dataclass(frozen=True, slots=True)
class ZoneStatistics:
    """
    Immutable summary of a single zone's activity.

    Aggregates every event that occurred in one zone within the analysed window
    into the occupancy counts and the utilization share the Analytics Layer
    exposes. ``per_source`` decomposes the same activity by event source.

    Attributes:
        zone: The zone identity the statistics belong to.
        event_count: Number of events that occurred in the zone.
        visitor_count: Number of *distinct* visitors seen in the zone (``0``
            when events carry no usable visitor identity). Never exceeds
            ``event_count`` (each event has at most one visitor).
        purchase_count: Number of purchase events that occurred in the zone.
        utilization: The zone's share of all zoned events, a fraction in
            ``[0, 1]`` (``event_count / report.zoned_events``). Expose it as a
            percentage with :attr:`utilization_percentage`.
        per_source: Per-source breakdowns (one :class:`SourceZoneStatistics` per
            contributing source), ordered by ``source`` name.

    Raises:
        ValueError: ``zone`` is empty, a count is negative, a sub-count exceeds
            ``event_count``, ``utilization`` is outside ``[0, 1]``, or the
            per-source breakdown does not reconcile with the zone totals.
    """

    zone: str
    event_count: int
    visitor_count: int
    purchase_count: int
    utilization: float
    per_source: tuple[SourceZoneStatistics, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "utilization", float(self.utilization))
        object.__setattr__(self, "per_source", tuple(self.per_source))

        if not self.zone:
            raise ValueError("zone must be a non-empty string")
        for name, value in (
            ("event_count", self.event_count),
            ("visitor_count", self.visitor_count),
            ("purchase_count", self.purchase_count),
        ):
            if value < 0:
                raise ValueError(f"{name} must be non-negative")
        if self.visitor_count > self.event_count:
            raise ValueError("visitor_count cannot exceed event_count")
        if self.purchase_count > self.event_count:
            raise ValueError("purchase_count cannot exceed event_count")
        if not (0.0 - _TOL <= self.utilization <= 1.0 + _TOL):
            raise ValueError("utilization must be within [0, 1]")

        self._validate_per_source()

    def _validate_per_source(self) -> None:
        seen: set[str] = set()
        source_events = 0
        source_purchases = 0
        source_visitors = 0
        for summary in self.per_source:
            if summary.source in seen:
                raise ValueError(
                    f"duplicate source in per_source: {summary.source!r}"
                )
            seen.add(summary.source)
            source_events += summary.event_count
            source_purchases += summary.purchase_count
            source_visitors += summary.visitor_count
        if source_events != self.event_count:
            raise ValueError(
                "per_source event counts must sum to event_count "
                f"({source_events} != {self.event_count})"
            )
        if source_purchases != self.purchase_count:
            raise ValueError(
                "per_source purchase counts must sum to purchase_count "
                f"({source_purchases} != {self.purchase_count})"
            )
        # A visitor seen from two different sources is one distinct visitor for
        # the zone but counted once per source, so the per-source distinct
        # counts can only over-count the zone total (union <= sum of parts).
        if source_visitors < self.visitor_count:
            raise ValueError(
                "per_source visitor counts must be >= zone visitor_count "
                f"({source_visitors} < {self.visitor_count})"
            )

    @property
    def utilization_percentage(self) -> float:
        """The zone's utilization expressed as a percentage (``share * 100``)."""
        return self.utilization * 100.0

    def source(self, source: str) -> SourceZoneStatistics | None:
        """Return the breakdown for ``source``, or ``None`` if it has none."""
        for summary in self.per_source:
            if summary.source == source:
                return summary
        return None


@dataclass(frozen=True, slots=True)
class ZoneReport:
    """
    Immutable result of a zone-analytics computation.

    Holds one :class:`ZoneStatistics` per zone that saw at least one event in
    the analysed window, ordered by zone name so the whole report stays
    immutable, hashable, and deterministic.

    Attributes:
        window: The :class:`AnalyticsWindow` the events were selected by.
        considered_events: Number of events scanned from the repository
            (including any that carried no usable zone).
        zoned_events: Number of scanned events that carried a usable zone — i.e.
            the number aggregated into ``zones``. Equal to the sum of every
            zone's ``event_count``.
        zones: Per-zone summaries, ordered by ``zone`` name.

    Raises:
        ValueError: A count is negative, ``zoned_events`` exceeds
            ``considered_events``, a zone appears twice, a zone has no events,
            the zone event counts do not sum to ``zoned_events``, or a zone's
            ``utilization`` is inconsistent with its share of ``zoned_events``.
    """

    window: AnalyticsWindow
    considered_events: int
    zoned_events: int
    zones: tuple[ZoneStatistics, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "zones", tuple(self.zones))

        if self.considered_events < 0:
            raise ValueError("considered_events must be non-negative")
        if self.zoned_events < 0:
            raise ValueError("zoned_events must be non-negative")
        if self.zoned_events > self.considered_events:
            raise ValueError("zoned_events cannot exceed considered_events")

        seen: set[str] = set()
        total_events = 0
        for zone in self.zones:
            if zone.zone in seen:
                raise ValueError(f"duplicate zone in zones: {zone.zone!r}")
            seen.add(zone.zone)
            if zone.event_count <= 0:
                raise ValueError(
                    f"zone {zone.zone!r} must have a positive event_count"
                )
            total_events += zone.event_count

        if total_events != self.zoned_events:
            raise ValueError(
                "zone event counts must sum to zoned_events "
                f"({total_events} != {self.zoned_events})"
            )

        if self.zoned_events == 0:
            if self.zones:
                raise ValueError("zones must be empty when zoned_events is 0")
            return

        for zone in self.zones:
            expected = zone.event_count / self.zoned_events
            if not _consistent(zone.utilization, expected):
                raise ValueError(
                    f"zone {zone.zone!r} utilization is inconsistent with its "
                    "share of zoned_events"
                )

    @property
    def is_empty(self) -> bool:
        """Whether no event carried a usable zone (no zone was aggregated)."""
        return self.zoned_events == 0

    @property
    def zone_names(self) -> tuple[str, ...]:
        """The zone identities present in the report, in report order."""
        return tuple(zone.zone for zone in self.zones)

    @property
    def busiest_zone(self) -> ZoneStatistics | None:
        """
        The zone with the most events, or ``None`` for an empty report.

        Ties are broken by zone name (the report is already name-ordered), so
        the result is deterministic.
        """
        best: ZoneStatistics | None = None
        for zone in self.zones:
            if best is None or zone.event_count > best.event_count:
                best = zone
        return best

    def zone(self, zone: str) -> ZoneStatistics | None:
        """Return the statistics for ``zone``, or ``None`` if it saw no events."""
        for summary in self.zones:
            if summary.zone == zone:
                return summary
        return None


class ZoneAnalytics(ABC):
    """
    Abstract, backend-neutral zone-analytics port.

    Behavioral contract (must hold for every implementation):

    * **Read-only** — computing zone statistics never mutates stored events.
    * **Backend neutrality** — inputs and outputs are domain value objects only
      (``AnalyticsWindow`` / ``ZoneReport``); no storage or query types appear
      in any signature.
    * **Empty-safe** — an empty dataset (or one whose events carry no usable
      zone) yields an empty ``ZoneReport``, never an error.
    * **Graceful extraction** — events without a usable zone are counted as
      *considered* but contribute to no zone.
    * **Domain-typed failures** — data-access problems are raised from
      ``analytics.ports.errors`` (``AnalyticsError`` / ``DataAccessError``),
      never as raw storage or driver exceptions.
    """

    @abstractmethod
    def zone_report(
        self,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
    ) -> ZoneReport:
        """
        Summarise per-zone activity over the selected events.

        Args:
            window: Time-range and source selection of events to consider.
                ``None`` (the default) means all persisted events, equivalent to
                ``AnalyticsWindow()``.
            event_types: Restrict to these event-type values (OR semantics).
                ``None`` (the default) considers every event type.

        Returns:
            A :class:`ZoneReport` with per-zone event / visitor / purchase
            counts, utilization shares, and per-source breakdowns.

        Raises:
            ValueError: An event-type filter contains an empty value.
            DataAccessError: Reading events through the repository failed.
        """
        raise NotImplementedError


__all__ = [
    "SourceZoneStatistics",
    "ZoneStatistics",
    "ZoneReport",
    "ZoneAnalytics",
]
