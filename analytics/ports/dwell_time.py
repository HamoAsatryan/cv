"""
analytics/ports/dwell_time.py
-----------------------------
The Dwell-Time analytics *port* and its result value objects — the third
milestone of the Analytics Engine.

Dwell time answers "how long do people linger?" by summarising the duration
values carried on events (e.g. a purchase event's ``cashier_seconds`` — the
consecutive time a shopper spent inside the cashier zone, produced by
``process_indoor``). It is the temporal counterpart to the conversion metric
(PLATFORM_ARCHITECTURE §1.4 "Analytics Layer"; IMPLEMENTATION_PLAN_V2
Milestone 4, "edge case handling for empty datasets").

``DwellTimeAnalytics`` is an abstraction (a Clean Architecture port): the future
Business Logic / UI layers depend on this interface, not on any concrete
implementation, and the interface is expressed purely in domain terms
(``AnalyticsWindow`` in, ``DwellTimeReport`` out) with no storage, query, or
backend leakage. The concrete implementation reads events exclusively through
the ``EventRepository`` abstraction (see
``analytics.dwell_time.event_dwell_time_analytics``).

The value objects are deliberately pure Python (immutable dataclasses of plain
floats/ints and nested tuples): this keeps the abstraction free of any array or
statistics library in its signatures and guarantees the returned result is truly
immutable and hashable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass

from analytics.ports.window import AnalyticsWindow

#: Percentiles computed by default when a caller does not request an explicit
#: set. Median (P50) plus the tail percentiles most useful for retail dwell
#: analysis (P90 / P95 / P99).
DEFAULT_PERCENTILES: tuple[float, ...] = (50.0, 90.0, 95.0, 99.0)

# Tolerance for the internal consistency checks of the value objects. Durations
# are aggregated with ``math.fsum`` so the residual error is tiny; this absolute
# floor plus a relative term (applied at the call sites) absorbs it.
_TOL = 1e-9


def _consistent(actual: float, expected: float) -> bool:
    """Whether ``actual`` equals ``expected`` within a float tolerance."""
    return abs(actual - expected) <= _TOL + 1e-9 * abs(expected)


@dataclass(frozen=True, slots=True)
class SourceDwellTime:
    """
    Immutable per-source dwell-time summary.

    One of these is produced for every event ``source`` that contributed at
    least one dwell-time sample within the analysed window, so callers can
    compare linger behaviour camera-by-camera without a second query.

    Attributes:
        source: Producer identity the statistics belong to (e.g.
            ``indoor_camera``).
        sample_count: Number of dwell-time samples from this source.
        total_seconds: Sum of the source's dwell-time samples.
        average_seconds: Mean dwell time (``total_seconds / sample_count``).
        minimum_seconds: Smallest dwell-time sample.
        maximum_seconds: Largest dwell-time sample.
        median_seconds: Median (P50) dwell time.

    Raises:
        ValueError: ``source`` is empty, a count is negative, a duration is
            negative, or the summary statistics are mutually inconsistent.
    """

    source: str
    sample_count: int
    total_seconds: float
    average_seconds: float
    minimum_seconds: float
    maximum_seconds: float
    median_seconds: float

    def __post_init__(self) -> None:
        if not self.source:
            raise ValueError("source must be a non-empty string")
        if self.sample_count < 0:
            raise ValueError("sample_count must be non-negative")
        for name, value in (
            ("total_seconds", self.total_seconds),
            ("average_seconds", self.average_seconds),
            ("minimum_seconds", self.minimum_seconds),
            ("maximum_seconds", self.maximum_seconds),
            ("median_seconds", self.median_seconds),
        ):
            if value < 0:
                raise ValueError(f"{name} must be non-negative")

        if self.sample_count == 0:
            for name, value in (
                ("total_seconds", self.total_seconds),
                ("average_seconds", self.average_seconds),
                ("minimum_seconds", self.minimum_seconds),
                ("maximum_seconds", self.maximum_seconds),
                ("median_seconds", self.median_seconds),
            ):
                if value != 0.0:
                    raise ValueError(
                        f"{name} must be 0.0 when there are no samples"
                    )
            return

        if self.maximum_seconds < self.minimum_seconds:
            raise ValueError("maximum_seconds must be >= minimum_seconds")
        if not (
            self.minimum_seconds - _TOL
            <= self.average_seconds
            <= self.maximum_seconds + _TOL
        ):
            raise ValueError(
                "average_seconds must lie within [minimum, maximum]"
            )
        if not (
            self.minimum_seconds - _TOL
            <= self.median_seconds
            <= self.maximum_seconds + _TOL
        ):
            raise ValueError(
                "median_seconds must lie within [minimum, maximum]"
            )
        if not _consistent(
            self.total_seconds, self.average_seconds * self.sample_count
        ):
            raise ValueError(
                "total_seconds is inconsistent with average_seconds and "
                "sample_count"
            )


@dataclass(frozen=True, slots=True)
class DwellTimeReport:
    """
    Immutable result of a dwell-time computation.

    Aggregates the dwell-time durations extracted from the selected events into
    the summary statistics the Analytics Layer exposes. Percentiles are stored
    as a sorted tuple of ``(percentile, value)`` pairs so the whole report stays
    immutable and hashable; look one up with :meth:`percentile`.

    Attributes:
        window: The :class:`AnalyticsWindow` the events were selected by.
        considered_events: Number of events scanned from the repository
            (including any that carried no usable dwell-time value).
        sample_count: Number of scanned events that carried a usable dwell-time
            value — i.e. the number of samples aggregated below.
        total_seconds: Sum of all dwell-time samples.
        average_seconds: Mean dwell time (``0.0`` for an empty dataset).
        median_seconds: Median (P50) dwell time (``0.0`` for an empty dataset).
        minimum_seconds: Smallest dwell-time sample (``0.0`` when empty).
        maximum_seconds: Largest dwell-time sample (``0.0`` when empty).
        percentiles: Ascending ``(percentile, value)`` pairs. ``percentile`` is
            in ``[0, 100]``; ``value`` is ``0.0`` for an empty dataset.
        per_source: Per-source summaries (one :class:`SourceDwellTime` per
            contributing source), ordered by ``source`` name.

    Raises:
        ValueError: A count is negative, ``sample_count`` exceeds
            ``considered_events``, a duration is negative, the statistics are
            mutually inconsistent, a percentile is out of ``[0, 100]``, or the
            per-source summaries do not reconcile with the totals.
    """

    window: AnalyticsWindow
    considered_events: int
    sample_count: int
    total_seconds: float
    average_seconds: float
    median_seconds: float
    minimum_seconds: float
    maximum_seconds: float
    percentiles: tuple[tuple[float, float], ...]
    per_source: tuple[SourceDwellTime, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "percentiles",
            tuple((float(p), float(v)) for p, v in self.percentiles),
        )
        object.__setattr__(self, "per_source", tuple(self.per_source))

        if self.considered_events < 0:
            raise ValueError("considered_events must be non-negative")
        if self.sample_count < 0:
            raise ValueError("sample_count must be non-negative")
        if self.sample_count > self.considered_events:
            raise ValueError(
                "sample_count cannot exceed considered_events"
            )
        for name, value in (
            ("total_seconds", self.total_seconds),
            ("average_seconds", self.average_seconds),
            ("median_seconds", self.median_seconds),
            ("minimum_seconds", self.minimum_seconds),
            ("maximum_seconds", self.maximum_seconds),
        ):
            if value < 0:
                raise ValueError(f"{name} must be non-negative")

        self._validate_percentiles()
        self._validate_statistics()
        self._validate_per_source()

    def _validate_percentiles(self) -> None:
        previous: float | None = None
        for percentile, value in self.percentiles:
            if not (0.0 <= percentile <= 100.0):
                raise ValueError("percentile must be within [0, 100]")
            if value < 0:
                raise ValueError("percentile value must be non-negative")
            if previous is not None and percentile < previous:
                raise ValueError("percentiles must be in ascending order")
            previous = percentile
            if self.sample_count > 0 and not (
                self.minimum_seconds - _TOL
                <= value
                <= self.maximum_seconds + _TOL
            ):
                raise ValueError(
                    "percentile value must lie within [minimum, maximum]"
                )

    def _validate_statistics(self) -> None:
        if self.sample_count == 0:
            for name, value in (
                ("total_seconds", self.total_seconds),
                ("average_seconds", self.average_seconds),
                ("median_seconds", self.median_seconds),
                ("minimum_seconds", self.minimum_seconds),
                ("maximum_seconds", self.maximum_seconds),
            ):
                if value != 0.0:
                    raise ValueError(
                        f"{name} must be 0.0 when there are no samples"
                    )
            return

        if self.maximum_seconds < self.minimum_seconds:
            raise ValueError("maximum_seconds must be >= minimum_seconds")
        if not (
            self.minimum_seconds - _TOL
            <= self.average_seconds
            <= self.maximum_seconds + _TOL
        ):
            raise ValueError(
                "average_seconds must lie within [minimum, maximum]"
            )
        if not (
            self.minimum_seconds - _TOL
            <= self.median_seconds
            <= self.maximum_seconds + _TOL
        ):
            raise ValueError(
                "median_seconds must lie within [minimum, maximum]"
            )
        if not _consistent(
            self.total_seconds, self.average_seconds * self.sample_count
        ):
            raise ValueError(
                "total_seconds is inconsistent with average_seconds and "
                "sample_count"
            )

    def _validate_per_source(self) -> None:
        seen: set[str] = set()
        source_samples = 0
        source_total = 0.0
        for summary in self.per_source:
            if summary.source in seen:
                raise ValueError(
                    f"duplicate source in per_source: {summary.source!r}"
                )
            seen.add(summary.source)
            source_samples += summary.sample_count
            source_total += summary.total_seconds
        if source_samples != self.sample_count:
            raise ValueError(
                "per_source sample counts must sum to sample_count "
                f"({source_samples} != {self.sample_count})"
            )
        if not _consistent(source_total, self.total_seconds):
            raise ValueError(
                "per_source totals must sum to total_seconds"
            )

    @property
    def is_empty(self) -> bool:
        """Whether no dwell-time sample was aggregated."""
        return self.sample_count == 0

    def percentile(self, percentile: float) -> float:
        """
        Return the computed value for ``percentile``.

        Args:
            percentile: A percentile in ``[0, 100]`` that was requested when the
                report was produced.

        Returns:
            The dwell-time value at that percentile (``0.0`` for an empty
            dataset).

        Raises:
            KeyError: ``percentile`` was not among the requested percentiles.
        """
        target = float(percentile)
        for computed, value in self.percentiles:
            if abs(computed - target) <= _TOL:
                return value
        raise KeyError(f"percentile {percentile!r} was not computed")

    def source(self, source: str) -> SourceDwellTime | None:
        """Return the summary for ``source``, or ``None`` if it has no samples."""
        for summary in self.per_source:
            if summary.source == source:
                return summary
        return None


class DwellTimeAnalytics(ABC):
    """
    Abstract, backend-neutral dwell-time analytics port.

    Behavioral contract (must hold for every implementation):

    * **Read-only** — computing dwell time never mutates stored events.
    * **Backend neutrality** — inputs and outputs are domain value objects only
      (``AnalyticsWindow`` / ``DwellTimeReport``); no storage or query types
      appear in any signature.
    * **Empty-safe** — an empty dataset (or one whose events carry no dwell-time
      value) yields an all-zero ``DwellTimeReport``, never an error.
    * **Graceful extraction** — events without a usable dwell-time value are
      counted as *considered* but contribute no sample.
    * **Domain-typed failures** — data-access problems are raised from
      ``analytics.ports.errors`` (``AnalyticsError`` / ``DataAccessError``),
      never as raw storage or driver exceptions.
    """

    @abstractmethod
    def dwell_time(
        self,
        window: AnalyticsWindow | None = None,
        *,
        event_types: Iterable[str] | None = None,
        percentiles: Iterable[float] | None = None,
    ) -> DwellTimeReport:
        """
        Summarise dwell time over the selected events.

        Args:
            window: Time-range and source selection of events to consider.
                ``None`` (the default) means all persisted events, equivalent to
                ``AnalyticsWindow()``.
            event_types: Restrict to these event-type values (OR semantics).
                ``None`` (the default) considers every event type.
            percentiles: Percentiles (each in ``[0, 100]``) to compute. ``None``
                (the default) computes :data:`DEFAULT_PERCENTILES`.

        Returns:
            A :class:`DwellTimeReport` with the aggregate statistics, requested
            percentiles, and per-source summaries.

        Raises:
            ValueError: A percentile is outside ``[0, 100]`` or an event-type
                filter contains an empty value.
            DataAccessError: Reading events through the repository failed.
        """
        raise NotImplementedError


__all__ = [
    "DEFAULT_PERCENTILES",
    "SourceDwellTime",
    "DwellTimeReport",
    "DwellTimeAnalytics",
]
