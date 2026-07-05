"""
analytics/zone/event_zone_analytics.py
--------------------------------------
The concrete Zone implementation: per-zone activity statistics computed from the
data persisted on events, read exclusively through the ``EventRepository``
abstraction.

``EventZoneAnalytics`` implements the ``ZoneAnalytics`` port. It depends **only**
on the storage *abstraction* (``EventRepository`` + ``EventQuery`` from
``storage.ports``) and on the domain event vocabulary (``Event`` /
``EventType``). It never imports a concrete backend (no SQLite, no driver), so it
works unchanged against any repository — SQLite today, PostgreSQL / ClickHouse /
Redis / Kafka later — exactly as the Storage design intends analytics to plug in
as an ``EventRepository`` reader (STORAGE_SYSTEM_DESIGN.md §7, §24.9).

Memory: events are consumed lazily through ``repository.stream`` and the full
``Event`` object is never retained. Per-zone event / purchase counts are running
integers; distinct-visitor counts require remembering which visitor identities
have been seen, so the engine keeps the minimum data possible for that — a set
of visitor ids per (zone, source). This is the "large scans" access pattern the
Storage System exposes ``stream`` for (STORAGE §18); the whole result ``Page``
is never materialized.

Zone, visitor, and purchase information is read from each event's *existing*
fields under injectable payload keys (default ``"zone"`` and ``"track_id"``) and
the configured purchase event type (default :attr:`EventType.PURCHASE`). No new
event field is invented: an event whose payload lacks a usable zone is counted
as *considered* but contributes to no zone, so heterogeneous event streams are
handled gracefully rather than raising.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Any

from event import Event
from event_types import EventType

from analytics.ports.errors import DataAccessError
from analytics.ports.window import AnalyticsWindow
from analytics.ports.zone import (
    SourceZoneStatistics,
    ZoneAnalytics,
    ZoneReport,
    ZoneStatistics,
)
from storage.ports.errors import StorageError
from storage.ports.event_repository import EventRepository
from storage.ports.query import EventQuery


class _SourceAccumulator:
    """Mutable running totals for one source within one zone."""

    __slots__ = ("event_count", "purchase_count", "visitors")

    def __init__(self) -> None:
        self.event_count = 0
        self.purchase_count = 0
        self.visitors: set[str] = set()

    def add(self, *, is_purchase: bool, visitor: str | None) -> None:
        self.event_count += 1
        if is_purchase:
            self.purchase_count += 1
        if visitor is not None:
            self.visitors.add(visitor)


class _ZoneAccumulator:
    """Mutable running totals for one zone, decomposed by source."""

    __slots__ = ("event_count", "purchase_count", "visitors", "sources")

    def __init__(self) -> None:
        self.event_count = 0
        self.purchase_count = 0
        self.visitors: set[str] = set()
        self.sources: dict[str, _SourceAccumulator] = {}

    def add(
        self, *, source: str, is_purchase: bool, visitor: str | None
    ) -> None:
        self.event_count += 1
        if is_purchase:
            self.purchase_count += 1
        if visitor is not None:
            self.visitors.add(visitor)
        self.sources.setdefault(source, _SourceAccumulator()).add(
            is_purchase=is_purchase, visitor=visitor
        )


class EventZoneAnalytics(ZoneAnalytics):
    """
    Zone analytics backed by an ``EventRepository``.

    Args:
        repository: The event repository to read from (any ``EventRepository``
            implementation). The analytics engine does not own its lifecycle and
            never closes it.
        zone_key: The ``payload`` key holding an event's zone identity. Defaults
            to ``"zone"``.
        visitor_key: The ``payload`` key holding an event's visitor identity,
            used for distinct-visitor counts. Defaults to ``"track_id"``.
        purchase_type: The ``event_type`` value that denotes a purchase, used
            for per-zone purchase counts. Defaults to :attr:`EventType.PURCHASE`.

    The keys and purchase type are injectable so the metric is not hard-wired to
    a single payload schema and stays unit-testable with arbitrary events.

    Raises:
        ValueError: ``zone_key``, ``visitor_key``, or ``purchase_type`` is empty.
    """

    def __init__(
        self,
        repository: EventRepository,
        *,
        zone_key: str = "zone",
        visitor_key: str = "track_id",
        purchase_type: str = EventType.PURCHASE,
    ) -> None:
        self._zone_key = str(zone_key)
        self._visitor_key = str(visitor_key)
        # Normalise to plain ``str`` so ``StrEnum`` values and plain strings key
        # identically against the stored ``event_type`` column.
        self._purchase_type = str(purchase_type)
        for name, value in (
            ("zone_key", self._zone_key),
            ("visitor_key", self._visitor_key),
            ("purchase_type", self._purchase_type),
        ):
            if not value:
                raise ValueError(f"{name} must be a non-empty value")
        self._repository = repository

    def zone_report(
        self,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
    ) -> ZoneReport:
        window = window if window is not None else AnalyticsWindow()
        types = self._normalise_event_types(event_types)

        accumulators: dict[str, _ZoneAccumulator] = {}
        considered = 0
        zoned = 0

        query = EventQuery(
            event_types=types,
            sources=window.sources,
            time_from=window.time_from,
            time_to=window.time_to,
        )
        for event in self._stream(query):
            considered += 1
            zone = self._zone_of(event.payload)
            if zone is None:
                continue
            zoned += 1
            accumulators.setdefault(zone, _ZoneAccumulator()).add(
                source=event.source,
                is_purchase=str(event.event_type) == self._purchase_type,
                visitor=self._visitor_of(event.payload),
            )

        return self._build_report(window, considered, zoned, accumulators)

    # ── Report assembly ────────────────────────────────────────────────────
    def _build_report(
        self,
        window: AnalyticsWindow,
        considered: int,
        zoned: int,
        accumulators: dict[str, _ZoneAccumulator],
    ) -> ZoneReport:
        zones = tuple(
            self._zone_statistics(zone, acc, zoned)
            for zone, acc in sorted(accumulators.items())
        )
        return ZoneReport(
            window=window,
            considered_events=considered,
            zoned_events=zoned,
            zones=zones,
        )

    @staticmethod
    def _zone_statistics(
        zone: str, acc: _ZoneAccumulator, zoned: int
    ) -> ZoneStatistics:
        per_source = tuple(
            SourceZoneStatistics(
                source=source,
                event_count=summary.event_count,
                visitor_count=len(summary.visitors),
                purchase_count=summary.purchase_count,
            )
            for source, summary in sorted(acc.sources.items())
        )
        utilization = acc.event_count / zoned if zoned else 0.0
        return ZoneStatistics(
            zone=zone,
            event_count=acc.event_count,
            visitor_count=len(acc.visitors),
            purchase_count=acc.purchase_count,
            utilization=utilization,
            per_source=per_source,
        )

    # ── Extraction ─────────────────────────────────────────────────────────
    def _zone_of(self, payload: dict[str, Any]) -> str | None:
        """
        Extract a zone identity from a payload.

        Accepts a non-empty string or an ``int`` (coerced to its decimal text);
        booleans are rejected (``bool`` is an ``int`` subclass but never a zone).
        A missing, empty, or otherwise unusable value yields ``None`` so the
        event is skipped rather than raising.
        """
        return self._identity(payload.get(self._zone_key))

    def _visitor_of(self, payload: dict[str, Any]) -> str | None:
        """Extract a visitor identity from a payload (same rules as zones)."""
        return self._identity(payload.get(self._visitor_key))

    @staticmethod
    def _identity(value: Any) -> str | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, str):
            return value or None
        if isinstance(value, int):
            return str(value)
        return None

    # ── Repository access ──────────────────────────────────────────────────
    def _stream(self, query: EventQuery) -> Iterator[Event]:
        """Lazily stream matching events, translating storage errors."""
        try:
            yield from self._repository.stream(query)
        except StorageError as exc:
            # Translate at the boundary so zone-analytics consumers never see a
            # storage/driver error type.
            raise DataAccessError(
                f"failed to stream events for zone analytics: {exc}"
            ) from exc

    # ── Input validation ───────────────────────────────────────────────────
    @staticmethod
    def _normalise_event_types(
        event_types: Iterable[str] | None,
    ) -> tuple[str, ...]:
        """Validate and freeze the optional event-type filter."""
        if event_types is None:
            return ()
        normalised = tuple(str(value) for value in event_types)
        for value in normalised:
            if not value:
                raise ValueError("event_types must not contain empty values")
        return normalised


__all__ = ["EventZoneAnalytics"]
