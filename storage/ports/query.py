"""
storage/ports/query.py
-----------------------
Backend-neutral value objects that make up the read side of the
``EventRepository`` contract (STORAGE_SYSTEM_DESIGN.md §4.2).

These are pure domain-level value objects. They contain no backend, driver,
SQL, or connection concerns, so every repository adapter (SQLite now;
PostgreSQL / ClickHouse / Redis / Kafka later) translates them uniformly.
Callers never write SQL — they describe *what* they want with an ``EventQuery``
and receive a ``Page`` of domain ``Event`` objects back.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Generic, TypeVar

T = TypeVar("T")


class SortOrder(Enum):
    """
    Ordering applied to a query result.

    Ordering is always by ``(timestamp, event_id)`` — the ``event_id`` acts as a
    stable tiebreaker so results (and replay order, §13) are deterministic.
    """

    ASCENDING = "asc"
    DESCENDING = "desc"


@dataclass(frozen=True, slots=True)
class EventQuery:
    """
    Immutable filter specification for reading events (§4.2).

    All fields are optional; an empty ``EventQuery()`` matches every event in
    ascending timestamp order. Filters combine with logical AND. Collections of
    values (``event_types``, ``sources``) match with OR semantics within the
    field.

    Attributes:
        event_types: Match events whose ``event_type`` is in this set.
        sources: Match events whose ``source`` is in this set.
        time_from: Inclusive lower bound on event ``timestamp`` (UTC).
        time_to: Exclusive upper bound on event ``timestamp`` (UTC).
        correlation_id: Match a ``correlation_id`` carried in event ``metadata``.
        limit: Maximum number of events to return (``None`` = unbounded).
        offset: Number of leading events to skip (for pagination).
        sort: Result ordering by timestamp then id.
    """

    event_types: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    time_from: datetime | None = None
    time_to: datetime | None = None
    correlation_id: str | None = None
    limit: int | None = None
    offset: int = 0
    sort: SortOrder = SortOrder.ASCENDING

    def __post_init__(self) -> None:
        object.__setattr__(self, "event_types", tuple(self.event_types))
        object.__setattr__(self, "sources", tuple(self.sources))

        if self.limit is not None and self.limit < 0:
            raise ValueError("limit must be non-negative")

        if self.offset < 0:
            raise ValueError("offset must be non-negative")

        if (
            self.time_from is not None
            and self.time_to is not None
            and self.time_from > self.time_to
        ):
            raise ValueError("time_from must not be after time_to")

        if not isinstance(self.sort, SortOrder):
            raise TypeError("sort must be a SortOrder")


@dataclass(frozen=True, slots=True)
class Page(Generic[T]):
    """
    An immutable, paginated slice of a query result (§4.1 ``query``).

    Attributes:
        items: The events in this page, already ordered per the query's ``sort``.
        total: Total number of events matching the query, ignoring
            ``limit`` / ``offset`` (i.e. the value ``count`` would return).
        limit: The ``limit`` that produced this page (``None`` = unbounded).
        offset: The ``offset`` that produced this page.
    """

    items: Sequence[T] = field(default_factory=tuple)
    total: int = 0
    limit: int | None = None
    offset: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "items", tuple(self.items))

        if self.total < 0:
            raise ValueError("total must be non-negative")

        if self.limit is not None and self.limit < 0:
            raise ValueError("limit must be non-negative")

        if self.offset < 0:
            raise ValueError("offset must be non-negative")

    @property
    def count(self) -> int:
        """Number of items in this page (not the total match count)."""
        return len(self.items)

    @property
    def has_more(self) -> bool:
        """Whether more matching events exist beyond this page."""
        return (self.offset + self.count) < self.total

    def __iter__(self) -> "Iterable[T]":
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)
