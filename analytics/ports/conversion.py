"""
analytics/ports/conversion.py
-----------------------------
The Conversion-Rate analytics *port* and its result value object — the first
milestone of the Analytics Engine.

Retail conversion rate answers "what fraction of visitors made a purchase?".
It is the foundational metric of the Analytics Layer (PLATFORM_ARCHITECTURE
§1.4 ``calculate_conversion_rate``; IMPLEMENTATION_PLAN_V2 Milestone 4,
acceptance criterion "conversion rates calculated accurately" with "edge case
handling for empty datasets").

``ConversionAnalytics`` is an abstraction (a Clean Architecture port): the
future Business Logic Layer depends on this interface, not on any concrete
implementation, and the interface is expressed purely in domain terms
(``AnalyticsWindow`` in, ``ConversionReport`` out) with no storage, query, or
backend leakage. The concrete implementation reads events exclusively through
the ``EventRepository`` abstraction (see
``analytics.conversion.event_conversion_analytics``).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from analytics.ports.window import AnalyticsWindow


@dataclass(frozen=True, slots=True)
class ConversionReport:
    """
    Immutable result of a conversion-rate computation.

    Attributes:
        window: The :class:`AnalyticsWindow` the metric was computed over.
        visitors: Number of visitor (entry) events in the window.
        purchases: Number of purchase events in the window.
        exits: Number of exit events in the window (reported for context; not
            part of the conversion-rate formula).
        conversion_rate: ``purchases / visitors`` as a fraction in ``[0, ∞)``.
            Defined as ``0.0`` when there are no visitors, so an empty dataset
            never raises (edge-case handling, Milestone 4). It is normally in
            ``[0.0, 1.0]``; a value above ``1.0`` indicates more purchases than
            recorded visitors (a data anomaly worth surfacing rather than
            hiding), so the raw ratio is preserved.

    Raises:
        ValueError: A count is negative, or ``conversion_rate`` is negative or
            inconsistent with the counts.
    """

    window: AnalyticsWindow
    visitors: int
    purchases: int
    exits: int
    conversion_rate: float

    def __post_init__(self) -> None:
        if self.visitors < 0:
            raise ValueError("visitors must be non-negative")
        if self.purchases < 0:
            raise ValueError("purchases must be non-negative")
        if self.exits < 0:
            raise ValueError("exits must be non-negative")
        if self.conversion_rate < 0:
            raise ValueError("conversion_rate must be non-negative")
        expected = (self.purchases / self.visitors) if self.visitors else 0.0
        if abs(self.conversion_rate - expected) > 1e-9:
            raise ValueError(
                "conversion_rate is inconsistent with visitors/purchases"
            )

    @property
    def conversion_percentage(self) -> float:
        """The conversion rate expressed as a percentage (``rate * 100``)."""
        return self.conversion_rate * 100.0


class ConversionAnalytics(ABC):
    """
    Abstract, backend-neutral conversion-rate analytics port.

    Behavioral contract (must hold for every implementation):

    * **Read-only** — computing a metric never mutates stored events.
    * **Backend neutrality** — inputs and outputs are domain value objects only
      (``AnalyticsWindow`` / ``ConversionReport``); no storage or query types
      appear in any signature.
    * **Empty-safe** — an empty dataset yields a ``ConversionReport`` with a
      ``0.0`` rate, never a division error.
    * **Domain-typed failures** — data-access problems are raised from
      ``analytics.ports.errors`` (``AnalyticsError`` / ``DataAccessError``),
      never as raw storage or driver exceptions.
    """

    @abstractmethod
    def conversion_rate(
        self, window: AnalyticsWindow | None = None
    ) -> ConversionReport:
        """
        Compute the conversion rate over ``window``.

        Args:
            window: Selection of events to consider. ``None`` (the default)
                means all persisted events, equivalent to ``AnalyticsWindow()``.

        Returns:
            A :class:`ConversionReport` with the visitor/purchase/exit counts
            and the derived rate.

        Raises:
            DataAccessError: Reading events through the repository failed.
        """
        raise NotImplementedError


__all__ = ["ConversionAnalytics", "ConversionReport"]
