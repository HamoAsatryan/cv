"""
tests/storage/test_event_repository_contract.py
-----------------------------------------------
Contract tests for the storage *abstraction* (STORAGE_SYSTEM_DESIGN.md §4, §5,
§23).

Only the ``EventRepository`` port and its value objects / errors exist so far
(no SQLite or other backend). These tests therefore verify:

* the structural contract of the port (it is abstract; the full method surface
  is declared; incomplete subclasses cannot be instantiated; the
  context-manager lifecycle is provided), and
* the value-object and error contracts (``EventQuery``, ``Page``, ``SortOrder``,
  ``StorageError`` hierarchy).

A small in-memory *fake* repository (``_FakeRepository``) is defined here purely
as a test double. It is not a shipped backend; it exists so the backend-agnostic
behavioral contract (idempotent ``save``, atomic ``save_many``, filter/sort/
paginate, ordered ``replay``) can be exercised against a concrete implementation
of the port, demonstrating Liskov substitutability.
"""

from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4

import pytest

from event import Event
from event_bus import EventBus
from storage import (
    EventQuery,
    EventRepository,
    HealthStatus,
    IntegrityError,
    Page,
    ReadError,
    SerializationError,
    SortOrder,
    StorageError,
    WriteError,
)


# ──────────────────────────────────────────────────────────────
# Test doubles
# ──────────────────────────────────────────────────────────────
class _RecordingBus(EventBus):
    """Minimal EventBus that records every published event, in order."""

    def __init__(self) -> None:
        self.published: list[Event] = []

    def publish(self, event: Event) -> None:
        self.published.append(event)

    def subscribe(self, event_type, callback) -> None:  # pragma: no cover
        raise NotImplementedError

    def unsubscribe(self, event_type, callback) -> None:  # pragma: no cover
        raise NotImplementedError

    def get_subscribers(self, event_type):  # pragma: no cover
        return []


class _FakeRepository(EventRepository):
    """In-memory reference implementation used only to exercise the contract."""

    def __init__(self) -> None:
        self._events: dict[UUID, Event] = {}
        self.closed = False

    def save(self, event: Event) -> UUID:
        self._events.setdefault(event.event_id, event)
        return event.event_id

    def save_many(self, events) -> int:
        materialized = list(events)
        written = 0
        # Atomic: stage first, commit at the end (all-or-nothing).
        staged: dict[UUID, Event] = {}
        for event in materialized:
            if event.event_id in self._events or event.event_id in staged:
                continue
            staged[event.event_id] = event
            written += 1
        self._events.update(staged)
        return written

    def get(self, event_id: UUID) -> Optional[Event]:
        return self._events.get(event_id)

    def exists(self, event_id: UUID) -> bool:
        return event_id in self._events

    def _matches(self, event: Event, q: EventQuery) -> bool:
        if q.event_types and event.event_type not in q.event_types:
            return False
        if q.sources and event.source not in q.sources:
            return False
        if q.time_from is not None and event.timestamp < q.time_from:
            return False
        if q.time_to is not None and event.timestamp >= q.time_to:
            return False
        if (
            q.correlation_id is not None
            and event.metadata.get("correlation_id") != q.correlation_id
        ):
            return False
        return True

    def _ordered(self, q: EventQuery) -> list[Event]:
        matches = [e for e in self._events.values() if self._matches(e, q)]
        matches.sort(key=lambda e: (e.timestamp, str(e.event_id)))
        if q.sort is SortOrder.DESCENDING:
            matches.reverse()
        return matches

    def query(self, query: EventQuery) -> Page[Event]:
        ordered = self._ordered(query)
        total = len(ordered)
        window = ordered[query.offset:]
        if query.limit is not None:
            window = window[: query.limit]
        return Page(
            items=window,
            total=total,
            limit=query.limit,
            offset=query.offset,
        )

    def stream(self, query: EventQuery):
        for event in self._ordered(query):
            yield event

    def count(self, query: EventQuery) -> int:
        return len(self._ordered(query))

    def replay(self, query: EventQuery, bus: EventBus, rate=None) -> int:
        replayed = 0
        for event in self.stream(query):
            bus.publish(event)
            replayed += 1
        return replayed

    def health_check(self) -> HealthStatus:
        return HealthStatus.UNAVAILABLE if self.closed else HealthStatus.HEALTHY

    def close(self) -> None:
        self.closed = True


# ──────────────────────────────────────────────────────────────
# Fixtures / helpers
# ──────────────────────────────────────────────────────────────
def _event(
    event_type: str = "entry",
    source: str = "entrance_camera",
    track_id: int = 1,
    timestamp: Optional[datetime] = None,
    metadata: Optional[dict] = None,
) -> Event:
    """Build a base-domain ``Event``.

    The port depends only on ``event.Event`` (not on the concrete CV event
    subclasses), so the contract is exercised with base events.
    """
    kwargs: dict = {}
    if timestamp is not None:
        kwargs["timestamp"] = timestamp
    return Event(
        event_type=event_type,
        source=source,
        payload={"track_id": track_id, "frame": 10, "time_sec": 1.0},
        metadata=metadata or {},
        **kwargs,
    )


def _entry(source: str = "entrance_camera", **kw) -> Event:
    return _event(event_type="entry", source=source, **kw)


@pytest.fixture
def repo() -> _FakeRepository:
    return _FakeRepository()


# ──────────────────────────────────────────────────────────────
# Structural contract of the port
# ──────────────────────────────────────────────────────────────
class TestPortStructure:
    def test_repository_is_abstract(self):
        with pytest.raises(TypeError):
            EventRepository()  # type: ignore[abstract]

    def test_declares_full_method_surface(self):
        expected = {
            "save",
            "save_many",
            "get",
            "exists",
            "query",
            "stream",
            "count",
            "replay",
            "health_check",
            "close",
        }
        assert expected <= set(EventRepository.__abstractmethods__)

    def test_incomplete_subclass_cannot_instantiate(self):
        class Partial(EventRepository):
            def save(self, event):  # only one method implemented
                return event.event_id

        with pytest.raises(TypeError):
            Partial()  # type: ignore[abstract]

    def test_complete_subclass_instantiates(self, repo):
        assert isinstance(repo, EventRepository)

    def test_replay_signature_has_optional_rate(self):
        sig = inspect.signature(EventRepository.replay)
        assert "rate" in sig.parameters
        assert sig.parameters["rate"].default is None

    def test_context_manager_returns_self_and_closes(self):
        repo = _FakeRepository()
        with repo as entered:
            assert entered is repo
            assert repo.closed is False
        assert repo.closed is True


# ──────────────────────────────────────────────────────────────
# Behavioral contract (LSP) exercised via the fake
# ──────────────────────────────────────────────────────────────
class TestWriteContract:
    def test_save_returns_event_id(self, repo):
        event = _entry()
        assert repo.save(event) == event.event_id

    def test_save_is_idempotent(self, repo):
        event = _entry()
        repo.save(event)
        repo.save(event)
        assert repo.count(EventQuery()) == 1

    def test_save_many_counts_new_writes(self, repo):
        events = [_event(source="c", track_id=i) for i in range(3)]
        assert repo.save_many(events) == 3
        assert repo.count(EventQuery()) == 3

    def test_save_many_tolerates_duplicates_in_batch(self, repo):
        event = _entry()
        assert repo.save_many([event, event]) == 1
        assert repo.count(EventQuery()) == 1

    def test_save_many_tolerates_already_persisted(self, repo):
        event = _entry()
        repo.save(event)
        assert repo.save_many([event]) == 0


class TestReadContract:
    def test_get_returns_event(self, repo):
        event = _entry()
        repo.save(event)
        fetched = repo.get(event.event_id)
        assert fetched is not None
        assert fetched.event_id == event.event_id

    def test_get_missing_returns_none(self, repo):
        assert repo.get(uuid4()) is None

    def test_exists(self, repo):
        event = _entry()
        assert repo.exists(event.event_id) is False
        repo.save(event)
        assert repo.exists(event.event_id) is True

    def test_query_filters_by_event_type(self, repo):
        entry = _entry()
        purchase = _event(event_type="purchase", source="indoor")
        repo.save_many([entry, purchase])
        page = repo.query(EventQuery(event_types=("purchase",)))
        assert page.total == 1
        assert page.items[0].event_type == "purchase"

    def test_query_filters_by_source(self, repo):
        repo.save(_entry(source="a"))
        repo.save(_event(event_type="exit", source="b"))
        page = repo.query(EventQuery(sources=("b",)))
        assert page.count == 1
        assert page.items[0].source == "b"

    def test_query_filters_by_time_window(self, repo):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        early = _event(source="c", track_id=1, timestamp=base)
        late = _event(source="c", track_id=2, timestamp=base + timedelta(hours=2))
        repo.save_many([early, late])
        page = repo.query(
            EventQuery(time_from=base, time_to=base + timedelta(hours=1))
        )
        assert page.total == 1
        assert page.items[0].event_id == early.event_id

    def test_query_orders_ascending_then_descending(self, repo):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        first = _event(source="c", track_id=1, timestamp=base)
        second = _event(
            source="c", track_id=2, timestamp=base + timedelta(minutes=1)
        )
        repo.save_many([second, first])

        asc = repo.query(EventQuery(sort=SortOrder.ASCENDING))
        assert [e.event_id for e in asc] == [first.event_id, second.event_id]

        desc = repo.query(EventQuery(sort=SortOrder.DESCENDING))
        assert [e.event_id for e in desc] == [second.event_id, first.event_id]

    def test_query_paginates(self, repo):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        events = [
            _event(source="c", track_id=i, timestamp=base + timedelta(minutes=i))
            for i in range(5)
        ]
        repo.save_many(events)
        page = repo.query(EventQuery(limit=2, offset=1))
        assert page.total == 5
        assert page.count == 2
        assert page.limit == 2
        assert page.offset == 1
        assert page.has_more is True
        assert [e.event_id for e in page] == [
            events[1].event_id,
            events[2].event_id,
        ]

    def test_count_matches_query(self, repo):
        repo.save_many([_event(source="c", track_id=i) for i in range(4)])
        assert repo.count(EventQuery()) == 4
        assert repo.count(EventQuery(event_types=("exit",))) == 0

    def test_stream_is_lazy_iterator(self, repo):
        repo.save(_entry())
        stream = repo.stream(EventQuery())
        assert iter(stream) is iter(stream) or hasattr(stream, "__next__")
        assert isinstance(next(stream), Event)


class TestReplayContract:
    def test_replay_publishes_in_timestamp_order(self, repo):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        first = _event(source="c", track_id=1, timestamp=base)
        second = _event(
            source="c", track_id=2, timestamp=base + timedelta(minutes=5)
        )
        repo.save_many([second, first])

        bus = _RecordingBus()
        replayed = repo.replay(EventQuery(), bus)

        assert replayed == 2
        assert [e.event_id for e in bus.published] == [
            first.event_id,
            second.event_id,
        ]

    def test_replay_preserves_event_identity(self, repo):
        event = _entry()
        repo.save(event)
        bus = _RecordingBus()
        repo.replay(EventQuery(), bus)
        assert bus.published[0].event_id == event.event_id

    def test_replay_does_not_mutate_storage(self, repo):
        repo.save(_entry())
        before = repo.count(EventQuery())
        repo.replay(EventQuery(), _RecordingBus())
        assert repo.count(EventQuery()) == before


class TestLifecycleContract:
    def test_health_check_returns_status(self, repo):
        assert repo.health_check() is HealthStatus.HEALTHY

    def test_close_is_reflected_by_health_check(self, repo):
        repo.close()
        assert repo.health_check() is HealthStatus.UNAVAILABLE

    def test_close_is_idempotent(self, repo):
        repo.close()
        repo.close()  # must not raise


# ──────────────────────────────────────────────────────────────
# EventQuery value-object contract (§4.2)
# ──────────────────────────────────────────────────────────────
class TestEventQuery:
    def test_defaults_match_everything(self):
        q = EventQuery()
        assert q.event_types == ()
        assert q.sources == ()
        assert q.time_from is None
        assert q.time_to is None
        assert q.correlation_id is None
        assert q.limit is None
        assert q.offset == 0
        assert q.sort is SortOrder.ASCENDING

    def test_is_immutable(self):
        q = EventQuery()
        with pytest.raises(Exception):
            q.limit = 5  # type: ignore[misc]

    def test_is_hashable(self):
        assert hash(EventQuery(event_types=("entry",))) is not None

    def test_iterables_coerced_to_tuples(self):
        q = EventQuery(event_types=["entry", "exit"], sources=["a"])
        assert q.event_types == ("entry", "exit")
        assert q.sources == ("a",)

    def test_negative_limit_rejected(self):
        with pytest.raises(ValueError):
            EventQuery(limit=-1)

    def test_negative_offset_rejected(self):
        with pytest.raises(ValueError):
            EventQuery(offset=-1)

    def test_inverted_time_window_rejected(self):
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with pytest.raises(ValueError):
            EventQuery(time_from=base + timedelta(hours=1), time_to=base)


# ──────────────────────────────────────────────────────────────
# Page value-object contract (§4.1)
# ──────────────────────────────────────────────────────────────
class TestPage:
    def test_empty_page_defaults(self):
        page: Page[Event] = Page()
        assert page.count == 0
        assert page.total == 0
        assert page.has_more is False
        assert list(page) == []

    def test_has_more_true_when_more_remain(self):
        page = Page(items=(1, 2), total=5, limit=2, offset=0)
        assert page.count == 2
        assert page.has_more is True

    def test_has_more_false_on_last_page(self):
        page = Page(items=(4, 5), total=5, limit=2, offset=3)
        assert page.has_more is False

    def test_len_and_iter(self):
        page = Page(items=[10, 20, 30], total=3)
        assert len(page) == 3
        assert list(page) == [10, 20, 30]

    def test_is_immutable(self):
        page = Page(items=(1,), total=1)
        with pytest.raises(Exception):
            page.total = 2  # type: ignore[misc]


# ──────────────────────────────────────────────────────────────
# Error hierarchy contract (§16)
# ──────────────────────────────────────────────────────────────
class TestErrorHierarchy:
    def test_all_derive_from_storage_error(self):
        for exc in (
            WriteError,
            IntegrityError,
            ReadError,
            SerializationError,
        ):
            assert issubclass(exc, StorageError)

    def test_integrity_error_is_a_write_error(self):
        assert issubclass(IntegrityError, WriteError)

    def test_storage_error_is_an_exception(self):
        assert issubclass(StorageError, Exception)
