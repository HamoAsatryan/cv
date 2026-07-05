"""
analytics/conversion/event_conversion_analytics.py
---------------------------------------------------
The first concrete Analytics Engine implementation: conversion rate computed
from persisted events, read exclusively through the ``EventRepository``
abstraction.

``EventConversionAnalytics`` implements the ``ConversionAnalytics`` port. It
depends **only** on the storage *abstraction* (``EventRepository`` +
``EventQuery`` from ``storage.ports``) and on the domain event-type vocabulary
(``EventType``). It never imports a concrete backend (no SQLite, no driver), so
it works unchanged against any repository — SQLite today, PostgreSQL / ClickHouse
/ Redis / Kafka later — exactly as the Storage design intends analytics to plug
in as an ``EventRepository`` reader (STORAGE_SYSTEM_DESIGN.md §7, §24.9).

Conversion rate is derived from cheap aggregate ``count`` queries (one per event
type), not by materializing events, so the computation stays bounded-memory and
scales to large datasets — it leans on the composite ``(event_type, timestamp)``
index the Storage System maintains for exactly this "dominant analytics access
path" (STORAGE §10).
"""

from __future__ import annotations

from event_types import EventType

from analytics.ports.conversion import ConversionAnalytics, ConversionReport
from analytics.ports.errors import DataAccessError
from analytics.ports.window import AnalyticsWindow
from storage.ports.errors import StorageError
from storage.ports.event_repository import EventRepository
from storage.ports.query import EventQuery


class EventConversionAnalytics(ConversionAnalytics):
    """
    Conversion-rate analytics backed by an ``EventRepository``.

    Args:
        repository: The event repository to read from (any ``EventRepository``
            implementation). The analytics engine does not own its lifecycle and
            never closes it.
        entry_type: The ``event_type`` value that denotes a visitor entry.
            Defaults to :attr:`EventType.ENTRY`.
        purchase_type: The ``event_type`` value that denotes a purchase.
            Defaults to :attr:`EventType.PURCHASE`.
        exit_type: The ``event_type`` value that denotes an exit. Defaults to
            :attr:`EventType.EXIT`.

    The event-type values are injectable so the metric is not hard-wired to the
    current CV vocabulary and stays unit-testable with arbitrary event types.

    Raises:
        ValueError: An event-type value is empty.
    """

    def __init__(
        self,
        repository: EventRepository,
        *,
        entry_type: str = EventType.ENTRY,
        purchase_type: str = EventType.PURCHASE,
        exit_type: str = EventType.EXIT,
    ) -> None:
        # Normalise to plain ``str`` so ``StrEnum`` values and plain strings key
        # identically against the stored ``event_type`` column.
        self._entry_type = str(entry_type)
        self._purchase_type = str(purchase_type)
        self._exit_type = str(exit_type)
        for name, value in (
            ("entry_type", self._entry_type),
            ("purchase_type", self._purchase_type),
            ("exit_type", self._exit_type),
        ):
            if not value:
                raise ValueError(f"{name} must be a non-empty event-type value")
        self._repository = repository

    def conversion_rate(
        self, window: AnalyticsWindow | None = None
    ) -> ConversionReport:
        window = window if window is not None else AnalyticsWindow()

        visitors = self._count(window, self._entry_type)
        purchases = self._count(window, self._purchase_type)
        exits = self._count(window, self._exit_type)

        rate = (purchases / visitors) if visitors else 0.0
        return ConversionReport(
            window=window,
            visitors=visitors,
            purchases=purchases,
            exits=exits,
            conversion_rate=rate,
        )

    def _count(self, window: AnalyticsWindow, event_type: str) -> int:
        """Count events of ``event_type`` in ``window`` via the repository."""
        query = EventQuery(
            event_types=(event_type,),
            sources=window.sources,
            time_from=window.time_from,
            time_to=window.time_to,
        )
        try:
            return self._repository.count(query)
        except StorageError as exc:
            # Translate at the boundary so analytics consumers never see a
            # storage/driver error type.
            raise DataAccessError(
                f"failed to count {event_type!r} events: {exc}"
            ) from exc


__all__ = ["EventConversionAnalytics"]
