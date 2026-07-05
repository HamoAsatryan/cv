"""
analytics/dwell_time/event_dwell_time_analytics.py
--------------------------------------------------
The concrete Dwell-Time implementation: dwell-time statistics computed from the
duration data persisted on events, read exclusively through the
``EventRepository`` abstraction.

``EventDwellTimeAnalytics`` implements the ``DwellTimeAnalytics`` port. It
depends **only** on the storage *abstraction* (``EventRepository`` +
``EventQuery`` from ``storage.ports``) and on the domain event vocabulary
(``Event``). It never imports a concrete backend (no SQLite, no driver), so it
works unchanged against any repository — SQLite today, PostgreSQL / ClickHouse /
Redis / Kafka later — exactly as the Storage design intends analytics to plug in
as an ``EventRepository`` reader (STORAGE_SYSTEM_DESIGN.md §7, §24.9).

Memory: events are consumed lazily through ``repository.stream`` and only the
single dwell-time *number* on each event is retained — never the full ``Event``
object and never the whole result ``Page``. Median and percentile statistics
require the sample values to be held, so the engine keeps the minimal data
possible (one float per contributing event), grouped per source. This is the
"large scans / replay" access pattern the Storage System exposes ``stream`` for
(STORAGE §18).

The dwell-time value is read from each event's ``payload`` under an injectable
key (default ``"cashier_seconds"`` — the only duration field the current CV
pipeline writes, produced by ``process_indoor`` for purchase events). No new
event field is invented: an event whose payload lacks a usable numeric duration
is counted as *considered* but contributes no sample, so heterogeneous event
streams (entries/exits, which carry no dwell value) are handled gracefully
rather than raising.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from typing import Any

from analytics.ports.dwell_time import (
    DEFAULT_PERCENTILES,
    DwellTimeAnalytics,
    DwellTimeReport,
    SourceDwellTime,
)
from analytics.ports.errors import DataAccessError
from analytics.ports.window import AnalyticsWindow
from event import Event
from storage.ports.errors import StorageError
from storage.ports.event_repository import EventRepository
from storage.ports.query import EventQuery


class EventDwellTimeAnalytics(DwellTimeAnalytics):
    """
    Dwell-time analytics backed by an ``EventRepository``.

    Args:
        repository: The event repository to read from (any ``EventRepository``
            implementation). The analytics engine does not own its lifecycle and
            never closes it.
        dwell_key: The ``payload`` key holding an event's dwell-time value in
            seconds. Defaults to ``"cashier_seconds"``.

    The dwell key is injectable so the metric is not hard-wired to a single
    payload schema and stays unit-testable with arbitrary events.

    Raises:
        ValueError: ``dwell_key`` is empty.
    """

    def __init__(
        self,
        repository: EventRepository,
        *,
        dwell_key: str = "cashier_seconds",
    ) -> None:
        self._dwell_key = str(dwell_key)
        if not self._dwell_key:
            raise ValueError("dwell_key must be a non-empty payload key")
        self._repository = repository

    def dwell_time(
        self,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
        percentiles: Iterable[float] | None = None,
    ) -> DwellTimeReport:
        window = window if window is not None else AnalyticsWindow()
        types = self._normalise_event_types(event_types)
        requested = self._normalise_percentiles(percentiles)

        # Group samples by source. The union of these lists is the overall
        # sample set, so nothing is stored twice. Peak memory is one float per
        # contributing event — the minimum required for median/percentiles.
        per_source_values: dict[str, list[float]] = {}
        considered = 0

        query = EventQuery(
            event_types=types,
            sources=window.sources,
            time_from=window.time_from,
            time_to=window.time_to,
        )
        for event in self._stream(query):
            considered += 1
            dwell = self._dwell_of(event.payload)
            if dwell is None:
                continue
            per_source_values.setdefault(event.source, []).append(dwell)

        return self._build_report(
            window, considered, per_source_values, requested
        )

    # ── Report assembly ────────────────────────────────────────────────────
    def _build_report(
        self,
        window: AnalyticsWindow,
        considered: int,
        per_source_values: dict[str, list[float]],
        requested: tuple[float, ...],
    ) -> DwellTimeReport:
        overall = sorted(
            value for values in per_source_values.values() for value in values
        )
        sample_count = len(overall)

        if sample_count:
            total = math.fsum(overall)
            average = total / sample_count
            minimum = overall[0]
            maximum = overall[-1]
            median = self._percentile(overall, 50.0)
            percentiles = tuple(
                (p, self._percentile(overall, p)) for p in requested
            )
        else:
            total = average = minimum = maximum = median = 0.0
            percentiles = tuple((p, 0.0) for p in requested)

        per_source = tuple(
            self._source_summary(source, values)
            for source, values in sorted(per_source_values.items())
        )

        return DwellTimeReport(
            window=window,
            considered_events=considered,
            sample_count=sample_count,
            total_seconds=total,
            average_seconds=average,
            median_seconds=median,
            minimum_seconds=minimum,
            maximum_seconds=maximum,
            percentiles=percentiles,
            per_source=per_source,
        )

    def _source_summary(
        self, source: str, values: list[float]
    ) -> SourceDwellTime:
        ordered = sorted(values)
        total = math.fsum(ordered)
        count = len(ordered)
        return SourceDwellTime(
            source=source,
            sample_count=count,
            total_seconds=total,
            average_seconds=total / count,
            minimum_seconds=ordered[0],
            maximum_seconds=ordered[-1],
            median_seconds=self._percentile(ordered, 50.0),
        )

    # ── Statistics ─────────────────────────────────────────────────────────
    @staticmethod
    def _percentile(ordered: list[float], percentile: float) -> float:
        """
        Linear-interpolated percentile of a pre-sorted, non-empty sample.

        Uses the same "linear" method as NumPy's default: the percentile maps to
        a fractional rank across ``[0, n - 1]`` and interpolates between the two
        straddling samples. ``P50`` is therefore the standard median.
        """
        if not ordered:
            return 0.0
        if len(ordered) == 1:
            return ordered[0]
        rank = (percentile / 100.0) * (len(ordered) - 1)
        low = math.floor(rank)
        high = math.ceil(rank)
        if low == high:
            return ordered[low]
        fraction = rank - low
        return ordered[low] * (1.0 - fraction) + ordered[high] * fraction

    # ── Extraction ─────────────────────────────────────────────────────────
    def _dwell_of(self, payload: dict[str, Any]) -> float | None:
        """
        Extract a non-negative, finite dwell-time value from a payload.

        Booleans are rejected (``bool`` is a subclass of ``int`` in Python but a
        boolean is never a duration); a missing, non-numeric, negative, or
        non-finite value yields ``None`` so the event is skipped rather than
        raising.
        """
        value = payload.get(self._dwell_key)
        if isinstance(value, bool):
            return None
        if not isinstance(value, (int, float)):
            return None
        number = float(value)
        if not math.isfinite(number) or number < 0.0:
            return None
        return number

    # ── Repository access ──────────────────────────────────────────────────
    def _stream(self, query: EventQuery) -> Iterator[Event]:
        """Lazily stream matching events, translating storage errors."""
        try:
            yield from self._repository.stream(query)
        except StorageError as exc:
            # Translate at the boundary so dwell-time consumers never see a
            # storage/driver error type.
            raise DataAccessError(
                f"failed to stream events for dwell time: {exc}"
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

    @staticmethod
    def _normalise_percentiles(
        percentiles: Iterable[float] | None,
    ) -> tuple[float, ...]:
        """Validate, de-duplicate, and sort the requested percentiles."""
        if percentiles is None:
            return DEFAULT_PERCENTILES
        unique: list[float] = []
        for raw in percentiles:
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError("percentiles must be numbers")
            value = float(raw)
            if not math.isfinite(value) or not (0.0 <= value <= 100.0):
                raise ValueError("percentiles must be within [0, 100]")
            if value not in unique:
                unique.append(value)
        return tuple(sorted(unique))


__all__ = ["EventDwellTimeAnalytics"]
