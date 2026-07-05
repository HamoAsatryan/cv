"""
analytics/ports/window.py
-------------------------
The ``AnalyticsWindow`` value object: a backend-neutral selection of the events
an analytics computation should consider.

An ``AnalyticsWindow`` is expressed purely in domain terms (a UTC time range and
an optional set of event sources). It contains no storage, query-language, or
backend concerns — the analytics *implementation* is responsible for translating
it into an ``EventRepository`` query. This keeps the analytics port free of any
dependency on a concrete storage backend (Dependency Inversion) and mirrors the
role ``EventQuery`` plays for the Storage System (STORAGE_SYSTEM_DESIGN.md §4.2).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class AnalyticsWindow:
    """
    Immutable selection of events for an analytics computation.

    All fields are optional; the default ``AnalyticsWindow()`` selects every
    persisted event (all time, all sources). Filters combine with logical AND;
    the collection of ``sources`` matches with OR semantics within the field.

    Attributes:
        time_from: Inclusive lower bound on event ``timestamp`` (UTC), or
            ``None`` for no lower bound.
        time_to: Exclusive upper bound on event ``timestamp`` (UTC), or ``None``
            for no upper bound. The bound is exclusive so adjacent windows tile
            without double-counting, matching ``EventQuery`` semantics.
        sources: Producer identities to restrict to (e.g. ``entrance_camera``).
            Empty means "all sources".

    Raises:
        ValueError: ``time_from`` is after ``time_to``.
    """

    time_from: datetime | None = None
    time_to: datetime | None = None
    sources: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "sources", tuple(self.sources))

        if (
            self.time_from is not None
            and self.time_to is not None
            and self.time_from > self.time_to
        ):
            raise ValueError("time_from must not be after time_to")

    @classmethod
    def all_time(cls, *, sources: Iterable[str] = ()) -> "AnalyticsWindow":
        """Build a window spanning all time, optionally restricted to sources."""
        return cls(sources=tuple(sources))


__all__ = ["AnalyticsWindow"]
