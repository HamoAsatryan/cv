"""
dashboard/ports/dashboard.py
----------------------------
The Dashboard *port* — the abstraction a dashboard consumer (a future Web UI /
REST API, PLATFORM_ARCHITECTURE §1.6) programs against.

``Dashboard`` is expressed purely in domain terms: an :class:`AnalyticsWindow`
and a set of :class:`DashboardSection` selectors go in, an immutable
:class:`DashboardSnapshot` comes out. No storage, query, analytics-reader,
event-bus, or backend type appears in any signature. Consumers depend on this
interface, never on the concrete :class:`~dashboard.dashboard_service.DashboardService`,
so the presentation surface stays stable while the wiring behind it can evolve.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Optional

from analytics import AnalyticsWindow

from dashboard.ports.models import DashboardSection, DashboardSnapshot


class Dashboard(ABC):
    """
    Abstract, read-only aggregator of the platform's analytics into one view.

    Behavioral contract (must hold for every implementation):

    * **Read-only** — producing a snapshot never mutates the analytics engine
      or storage; it only issues read-only analytics queries.
    * **Reuse, not duplication** — the returned reports are the exact analytics
      value objects the Analytics Engine computes; the dashboard performs no
      metric calculation of its own.
    * **Immutable output** — :meth:`snapshot` / :meth:`refresh` return a
      :class:`DashboardSnapshot` value object that never changes afterwards.
    * **Thread safety** — implementations must be safe to call concurrently
      from multiple threads; a snapshot reflects a consistent view.
    * **Backend neutrality** — inputs and outputs are domain value objects only
      (``AnalyticsWindow`` / ``DashboardSection`` / ``DashboardSnapshot``).
    * **Domain-typed failures** — failures surface as
      ``dashboard.ports.errors.DashboardError`` subclasses, never as raw
      analytics/storage/driver exceptions.
    """

    @abstractmethod
    def snapshot(
        self,
        window: AnalyticsWindow | None = None,
        *,
        sections: Optional[Iterable[DashboardSection]] = None,
    ) -> DashboardSnapshot:
        """
        Generate a dashboard view over the selected events.

        Args:
            window: Time-range and source selection every metric is computed
                over. ``None`` (the default) means all analytics data,
                equivalent to ``AnalyticsWindow()``. Its ``time_from`` /
                ``time_to`` express a historical window and its ``sources``
                express a source filter.
            sections: The sections to compute. ``None`` (the default) generates
                the full view (every section). Passing a subset yields a
                partial view; sections not requested are ``None`` on the result.

        Returns:
            An immutable :class:`DashboardSnapshot` consistent as of the moment
            it was produced.

        Raises:
            DashboardDataError: A required analytics read failed and the
                dashboard is configured not to degrade gracefully.
        """
        raise NotImplementedError

    @abstractmethod
    def refresh(
        self,
        previous: DashboardSnapshot,
        sections: Iterable[DashboardSection],
        *,
        window: AnalyticsWindow | None = None,
    ) -> DashboardSnapshot:
        """
        Produce a new snapshot recomputing only ``sections``, reusing the rest.

        This is the partial-refresh path: only the requested sections are
        recomputed; every other section is carried over unchanged from
        ``previous``, so a caller can cheaply re-poll fast-moving metrics
        without regenerating the whole view.

        Args:
            previous: The snapshot to refresh from; its unrefreshed sections are
                carried over verbatim.
            sections: The sections to recompute (must not be empty).
            window: The window to recompute the refreshed sections over.
                ``None`` (the default) reuses ``previous.window`` so the merged
                view stays internally consistent.

        Returns:
            A new immutable :class:`DashboardSnapshot`.

        Raises:
            ValueError: ``sections`` is empty, or ``window`` differs from
                ``previous.window`` while carrying over sections computed over a
                different window (the merged view would be inconsistent).
            DashboardDataError: A required analytics read failed and the
                dashboard is configured not to degrade gracefully.
        """
        raise NotImplementedError

    @property
    @abstractmethod
    def refresh_interval_seconds(self) -> float:
        """The configured cadence (seconds) at which the view should refresh."""
        raise NotImplementedError


__all__ = ["Dashboard"]
