"""
tests/storage/test_sqlite_repository.py
---------------------------------------
Unit tests for the SQLite ``EventRepository`` adapter (STORAGE_SYSTEM_DESIGN.md
§6, §8-§19, §23).

Layered per the design's testing strategy (§23):

* **Behavioral contract (LSP)** — idempotent ``save``, atomic ``save_many``,
  ``get`` / ``exists``, ``query`` filter/sort/pagination, lazy ``stream``,
  ordered ``replay`` — the same behavior every backend must satisfy.
* **SQLite adapter specifics** — schema creation, forward-only migrations,
  PRAGMAs (WAL / foreign_keys), mapper round-trip.
* **Transactions / atomicity** — all-or-nothing batch, rollback on error.
* **Error handling** — driver→domain translation, transient retry, closed-repo
  guard, corrupted-record safety.
* **Thread safety** — concurrent writers and readers on a WAL file database.

Isolation: in-memory SQLite (a fresh shared-cache store per repository) and
temp-file databases via ``tmp_path``; no real cameras/video, deterministic and
CI-friendly.
"""

from __future__ import annotations

import concurrent.futures
import sqlite3
import types
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4

import pytest

from event import Event
from event_bus import EventBus
from storage import (
    EventQuery,
    HealthStatus,
    IntegrityError,
    Page,
    ReadError,
    SerializationError,
    SortOrder,
    SQLiteEventRepository,
    StorageError,
    TransientError,
    WriteError,
)
from storage.serialization.json_serializer import JsonEventSerializer
from storage.sqlite import SQLiteConnectionManager
from storage.sqlite.schema import EVENTS_TABLE, SCHEMA_VERSION, SCHEMA_VERSION_TABLE
from storage.sqlite.sqlite_repository import _INSERT_SQL, _translate

try:
    from event_types import EntryEvent, EventType, ExitEvent, PurchaseEvent

    EVENT_TYPES_AVAILABLE = True
except Exception:  # noqa: BLE001
    EVENT_TYPES_AVAILABLE = False

requires_cv_events = pytest.mark.skipif(
    not EVENT_TYPES_AVAILABLE,
    reason="event_types (concrete CV events) not importable in this environment",
)

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


# ──────────────────────────────────────────────────────────────
# Helpers / fixtures
# ──────────────────────────────────────────────────────────────
def _ev(
    event_type: str = "alpha",
    source: str = "cam",
    track_id: int = 1,
    timestamp: Optional[datetime] = None,
    metadata: Optional[dict] = None,
) -> Event:
    """Build a base ``Event`` with an *unregistered* type by default.

    Using an unregistered ``event_type`` keeps reconstruction as base ``Event``
    (no CV payload validation), so filter/order/count assertions are unaffected
    by subclass reconstruction. Concrete-subclass behavior is tested separately.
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


@pytest.fixture
def repo():
    """A fresh in-memory repository, closed on teardown."""
    repository = SQLiteEventRepository(":memory:")
    try:
        yield repository
    finally:
        repository.close()


@pytest.fixture
def file_repo(tmp_path):
    """A fresh temp-file (WAL) repository, closed on teardown."""
    repository = SQLiteEventRepository(str(tmp_path / "events.db"))
    try:
        yield repository
    finally:
        repository.close()


# ──────────────────────────────────────────────────────────────
# Schema initialization & migrations (§8-§10, §18)
# ──────────────────────────────────────────────────────────────
class TestSchemaAndMigrations:
    def test_is_an_event_repository(self, repo):
        from storage import EventRepository

        assert isinstance(repo, EventRepository)

    def test_schema_version_recorded(self, repo):
        assert repo.schema_version == SCHEMA_VERSION

    def test_tables_created(self, repo):
        conn = repo._connections.connection()
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert EVENTS_TABLE in names
        assert SCHEMA_VERSION_TABLE in names

    def test_indexes_created(self, repo):
        conn = repo._connections.connection()
        idx = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            ).fetchall()
        }
        assert {
            "idx_events_timestamp",
            "idx_events_type_time",
            "idx_events_source_time",
        } <= idx

    def test_migrations_idempotent_on_reopen(self, tmp_path):
        path = str(tmp_path / "reopen.db")
        first = SQLiteEventRepository(path)
        first.save(_ev())
        assert first.schema_version == SCHEMA_VERSION
        first.close()

        second = SQLiteEventRepository(path)
        assert second.schema_version == SCHEMA_VERSION
        assert second.count(EventQuery()) == 1  # data persisted
        # Re-opening must not re-apply the migration: exactly one version row.
        assert _schema_version_rows(second) == 1
        second.close()


def _schema_version_rows(repository: SQLiteEventRepository) -> int:
    conn = repository._connections.connection()
    return int(
        conn.execute(
            f"SELECT COUNT(*) FROM {SCHEMA_VERSION_TABLE}"
        ).fetchone()[0]
    )


# ──────────────────────────────────────────────────────────────
# PRAGMAs (§6)
# ──────────────────────────────────────────────────────────────
class TestPragmas:
    def test_wal_mode_on_file_database(self, file_repo):
        conn = file_repo._connections.connection()
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"

    def test_foreign_keys_enabled(self, file_repo):
        conn = file_repo._connections.connection()
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    def test_busy_timeout_applied(self, tmp_path):
        repo = SQLiteEventRepository(
            str(tmp_path / "bt.db"), busy_timeout_ms=1234
        )
        conn = repo._connections.connection()
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 1234
        repo.close()


# ──────────────────────────────────────────────────────────────
# Mapper round-trip (§11)
# ──────────────────────────────────────────────────────────────
class TestMapperRoundTrip:
    def test_save_get_round_trip_base_event(self, repo):
        event = _ev(metadata={"camera": "c1"})
        repo.save(event)
        restored = repo.get(event.event_id)
        assert restored == event
        assert type(restored) is Event

    @requires_cv_events
    def test_round_trip_reconstructs_subclass(self, repo):
        event = EntryEvent(
            source="cam",
            payload={"track_id": 3, "frame": 5, "time_sec": 2.0},
        )
        repo.save(event)
        restored = repo.get(event.event_id)
        assert type(restored) is EntryEvent
        assert restored == event


# ──────────────────────────────────────────────────────────────
# Write contract (§12, §14) — LSP
# ──────────────────────────────────────────────────────────────
class TestWriteContract:
    def test_save_returns_event_id(self, repo):
        event = _ev()
        assert repo.save(event) == event.event_id

    def test_save_is_idempotent(self, repo):
        event = _ev()
        repo.save(event)
        repo.save(event)
        assert repo.count(EventQuery()) == 1

    def test_save_many_counts_new_writes(self, repo):
        events = [_ev(track_id=i) for i in range(3)]
        assert repo.save_many(events) == 3
        assert repo.count(EventQuery()) == 3

    def test_save_many_tolerates_duplicates_in_batch(self, repo):
        event = _ev()
        assert repo.save_many([event, event]) == 1
        assert repo.count(EventQuery()) == 1

    def test_save_many_tolerates_already_persisted(self, repo):
        event = _ev()
        repo.save(event)
        assert repo.save_many([event]) == 0

    def test_save_many_empty_is_zero(self, repo):
        assert repo.save_many([]) == 0

    def test_save_many_accepts_generator(self, repo):
        assert repo.save_many(_ev(track_id=i) for i in range(4)) == 4


# ──────────────────────────────────────────────────────────────
# Read contract (§4.1, §10) — LSP
# ──────────────────────────────────────────────────────────────
class TestReadContract:
    def test_get_missing_returns_none(self, repo):
        assert repo.get(uuid4()) is None

    def test_exists(self, repo):
        event = _ev()
        assert repo.exists(event.event_id) is False
        repo.save(event)
        assert repo.exists(event.event_id) is True

    def test_query_filters_by_event_type(self, repo):
        repo.save_many([_ev(event_type="alpha"), _ev(event_type="beta")])
        page = repo.query(EventQuery(event_types=("beta",)))
        assert page.total == 1
        assert page.items[0].event_type == "beta"

    def test_query_filters_by_multiple_types_or(self, repo):
        repo.save_many(
            [
                _ev(event_type="alpha"),
                _ev(event_type="beta"),
                _ev(event_type="gamma"),
            ]
        )
        page = repo.query(EventQuery(event_types=("alpha", "gamma")))
        assert page.total == 2

    def test_query_filters_by_source(self, repo):
        repo.save(_ev(source="a"))
        repo.save(_ev(source="b"))
        page = repo.query(EventQuery(sources=("b",)))
        assert page.count == 1
        assert page.items[0].source == "b"

    def test_query_filters_by_time_window(self, repo):
        early = _ev(track_id=1, timestamp=BASE_TS)
        late = _ev(track_id=2, timestamp=BASE_TS + timedelta(hours=2))
        repo.save_many([early, late])
        page = repo.query(
            EventQuery(time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1))
        )
        assert page.total == 1
        assert page.items[0].event_id == early.event_id

    def test_time_to_is_exclusive(self, repo):
        at = _ev(timestamp=BASE_TS)
        repo.save(at)
        # upper bound equal to the event's timestamp excludes it
        page = repo.query(EventQuery(time_to=BASE_TS))
        assert page.total == 0

    def test_query_filters_by_correlation_id(self, repo):
        repo.save(_ev(metadata={"correlation_id": "x"}))
        repo.save(_ev(metadata={"correlation_id": "y"}))
        repo.save(_ev(metadata={}))
        page = repo.query(EventQuery(correlation_id="x"))
        assert page.total == 1

    def test_query_orders_ascending_then_descending(self, repo):
        first = _ev(track_id=1, timestamp=BASE_TS)
        second = _ev(track_id=2, timestamp=BASE_TS + timedelta(minutes=1))
        repo.save_many([second, first])

        asc = repo.query(EventQuery(sort=SortOrder.ASCENDING))
        assert [e.event_id for e in asc] == [first.event_id, second.event_id]

        desc = repo.query(EventQuery(sort=SortOrder.DESCENDING))
        assert [e.event_id for e in desc] == [second.event_id, first.event_id]

    def test_query_paginates(self, repo):
        events = [
            _ev(track_id=i, timestamp=BASE_TS + timedelta(minutes=i))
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

    def test_query_offset_without_limit(self, repo):
        events = [
            _ev(track_id=i, timestamp=BASE_TS + timedelta(minutes=i))
            for i in range(3)
        ]
        repo.save_many(events)
        page = repo.query(EventQuery(offset=1))
        assert page.total == 3
        assert [e.event_id for e in page] == [
            events[1].event_id,
            events[2].event_id,
        ]

    def test_count_matches_query(self, repo):
        repo.save_many([_ev(track_id=i) for i in range(4)])
        assert repo.count(EventQuery()) == 4
        assert repo.count(EventQuery(event_types=("nope",))) == 0

    def test_stream_is_lazy_generator(self, repo):
        repo.save(_ev())
        stream = repo.stream(EventQuery())
        assert isinstance(stream, types.GeneratorType)
        assert isinstance(next(stream), Event)

    def test_stream_orders_and_yields_all(self, repo):
        events = [
            _ev(track_id=i, timestamp=BASE_TS + timedelta(minutes=i))
            for i in range(3)
        ]
        repo.save_many(list(reversed(events)))
        streamed = list(repo.stream(EventQuery()))
        assert [e.event_id for e in streamed] == [e.event_id for e in events]


# ──────────────────────────────────────────────────────────────
# Replay (§13) — LSP
# ──────────────────────────────────────────────────────────────
class TestReplay:
    def test_replay_publishes_in_timestamp_order(self, repo):
        first = _ev(track_id=1, timestamp=BASE_TS)
        second = _ev(track_id=2, timestamp=BASE_TS + timedelta(minutes=5))
        repo.save_many([second, first])
        bus = _RecordingBus()
        assert repo.replay(EventQuery(), bus) == 2
        assert [e.event_id for e in bus.published] == [
            first.event_id,
            second.event_id,
        ]

    def test_replay_forces_ascending_even_for_descending_query(self, repo):
        first = _ev(track_id=1, timestamp=BASE_TS)
        second = _ev(track_id=2, timestamp=BASE_TS + timedelta(minutes=5))
        repo.save_many([second, first])
        bus = _RecordingBus()
        repo.replay(EventQuery(sort=SortOrder.DESCENDING), bus)
        assert [e.event_id for e in bus.published] == [
            first.event_id,
            second.event_id,
        ]

    def test_replay_preserves_event_identity(self, repo):
        event = _ev()
        repo.save(event)
        bus = _RecordingBus()
        repo.replay(EventQuery(), bus)
        assert bus.published[0].event_id == event.event_id

    def test_replay_does_not_mutate_storage(self, repo):
        repo.save(_ev())
        before = repo.count(EventQuery())
        repo.replay(EventQuery(), _RecordingBus())
        assert repo.count(EventQuery()) == before

    def test_replay_rejects_non_positive_rate(self, repo):
        with pytest.raises(ValueError):
            repo.replay(EventQuery(), _RecordingBus(), rate=0)

    def test_replay_with_rate_is_paced(self, repo):
        repo.save_many([_ev(track_id=i) for i in range(3)])
        bus = _RecordingBus()
        # A high rate keeps the test fast while exercising the pacing branch.
        assert repo.replay(EventQuery(), bus, rate=1000.0) == 3


# ──────────────────────────────────────────────────────────────
# Lifecycle (§17)
# ──────────────────────────────────────────────────────────────
class TestLifecycle:
    def test_health_check_healthy(self, repo):
        assert repo.health_check() is HealthStatus.HEALTHY

    def test_health_check_unavailable_after_close(self, repo):
        repo.close()
        assert repo.health_check() is HealthStatus.UNAVAILABLE

    def test_close_is_idempotent(self, repo):
        repo.close()
        repo.close()

    def test_closed_repo_rejects_operations(self, repo):
        repo.close()
        with pytest.raises(StorageError):
            repo.save(_ev())
        with pytest.raises(StorageError):
            repo.count(EventQuery())

    def test_context_manager(self, tmp_path):
        with SQLiteEventRepository(str(tmp_path / "cm.db")) as repository:
            assert repository.health_check() is HealthStatus.HEALTHY
            repository.save(_ev())
        assert repository.health_check() is HealthStatus.UNAVAILABLE


# ──────────────────────────────────────────────────────────────
# Transactions / atomicity (§14, §15)
# ──────────────────────────────────────────────────────────────
class _PoisonSerializer(JsonEventSerializer):
    """Serializer that raises for one specific event, to abort a batch."""

    def __init__(self, bad_id: UUID) -> None:
        super().__init__()
        self._bad = bad_id

    def serialize(self, event):
        if event.event_id == self._bad:
            raise SerializationError("poisoned event")
        return super().serialize(event)


class TestTransactions:
    def test_save_many_aborts_atomically_on_serialization_error(self, tmp_path):
        good = _ev(track_id=1)
        bad = _ev(track_id=2)
        repo = SQLiteEventRepository(
            str(tmp_path / "atomic.db"),
            serializer=_PoisonSerializer(bad.event_id),
        )
        with pytest.raises(SerializationError):
            repo.save_many([good, bad])
        # All-or-nothing: nothing from the batch is persisted.
        assert repo.count(EventQuery()) == 0
        repo.close()

    def test_transaction_rolls_back_on_error(self, repo):
        params = repo._mapper.to_parameters(
            _ev(), ingested_at_utc=BASE_TS.isoformat()
        )
        with pytest.raises(RuntimeError):
            with repo._connections.transaction() as conn:
                conn.execute(_INSERT_SQL, params)
                raise RuntimeError("boom")
        assert repo.count(EventQuery()) == 0

    def test_transaction_commits_on_success(self, repo):
        params = repo._mapper.to_parameters(
            _ev(), ingested_at_utc=BASE_TS.isoformat()
        )
        with repo._connections.transaction() as conn:
            conn.execute(_INSERT_SQL, params)
        assert repo.count(EventQuery()) == 1


# ──────────────────────────────────────────────────────────────
# Error handling & translation (§16)
# ──────────────────────────────────────────────────────────────
class TestErrorTranslation:
    def test_translate_integrity(self):
        err = _translate(sqlite3.IntegrityError("dup"), "save", write=True)
        assert isinstance(err, IntegrityError)

    def test_translate_transient_locked(self):
        err = _translate(
            sqlite3.OperationalError("database is locked"), "save", write=True
        )
        assert isinstance(err, TransientError)

    def test_translate_write(self):
        err = _translate(
            sqlite3.OperationalError("no such column"), "save", write=True
        )
        assert isinstance(err, WriteError)
        assert not isinstance(err, TransientError)

    def test_translate_read(self):
        err = _translate(sqlite3.DatabaseError("boom"), "query", write=False)
        assert isinstance(err, ReadError)

    def test_run_retries_transient_then_succeeds(self, repo):
        repo._retry_backoff_s = 0.0
        calls = {"n": 0}

        def fn() -> str:
            calls["n"] += 1
            if calls["n"] < 3:
                raise sqlite3.OperationalError("database is locked")
            return "ok"

        assert repo._run("op", fn, write=True) == "ok"
        assert calls["n"] == 3

    def test_run_raises_transient_after_max_retries(self, repo):
        repo._retry_backoff_s = 0.0
        repo._max_retries = 2

        def fn() -> str:
            raise sqlite3.OperationalError("database is locked")

        with pytest.raises(TransientError):
            repo._run("op", fn, write=True)


# ──────────────────────────────────────────────────────────────
# Corrupted-record safety (§16, §17)
# ──────────────────────────────────────────────────────────────
class TestCorruptionSafety:
    def _insert_corrupt(self, repo: SQLiteEventRepository) -> UUID:
        corrupt_id = uuid4()
        params = {
            "event_id": str(corrupt_id),
            "event_type": "alpha",
            "source": "cam",
            "timestamp_utc": BASE_TS.isoformat(),
            "payload": "{not valid json",
            "metadata": "{}",
            "schema_version": SCHEMA_VERSION,
            "ingested_at_utc": BASE_TS.isoformat(),
        }
        with repo._connections.transaction() as conn:
            conn.execute(_INSERT_SQL, params)
        return corrupt_id

    def test_get_corrupt_record_raises_read_error(self, repo):
        corrupt_id = self._insert_corrupt(repo)
        with pytest.raises(ReadError):
            repo.get(corrupt_id)

    def test_query_skips_corrupt_records(self, repo):
        good = _ev()
        repo.save(good)
        self._insert_corrupt(repo)
        page = repo.query(EventQuery())
        ids = {e.event_id for e in page.items}
        assert ids == {good.event_id}  # corrupt skipped from items

    def test_count_includes_corrupt_records(self, repo):
        repo.save(_ev())
        self._insert_corrupt(repo)
        # COUNT(*) does not deserialize, so it sees every stored row.
        assert repo.count(EventQuery()) == 2

    def test_stream_skips_corrupt_records(self, repo):
        good = _ev()
        repo.save(good)
        self._insert_corrupt(repo)
        streamed = list(repo.stream(EventQuery()))
        assert [e.event_id for e in streamed] == [good.event_id]


# ──────────────────────────────────────────────────────────────
# Concrete CV subclasses through the repository (§11)
# ──────────────────────────────────────────────────────────────
@requires_cv_events
class TestConcreteEventsThroughRepository:
    def test_all_cv_types_round_trip(self, repo):
        entry = EntryEvent(
            source="entrance",
            payload={"track_id": 1, "frame": 1, "time_sec": 1.0},
        )
        exit_ = ExitEvent(
            source="entrance",
            payload={"track_id": 1, "frame": 2, "time_sec": 2.0},
        )
        purchase = PurchaseEvent(
            source="cashier",
            payload={
                "track_id": 2,
                "frame": 3,
                "time_sec": 3.0,
                "cashier_seconds": 8.0,
            },
        )
        repo.save_many([entry, exit_, purchase])

        got_entry = repo.get(entry.event_id)
        got_purchase = repo.get(purchase.event_id)
        assert type(got_entry) is EntryEvent
        assert type(got_purchase) is PurchaseEvent
        assert got_purchase.payload["cashier_seconds"] == 8.0

    def test_filter_by_purchase_type(self, repo):
        repo.save(
            EntryEvent(
                source="e",
                payload={"track_id": 1, "frame": 1, "time_sec": 1.0},
            )
        )
        repo.save(
            PurchaseEvent(
                source="c",
                payload={
                    "track_id": 1,
                    "frame": 1,
                    "time_sec": 1.0,
                    "cashier_seconds": 5.0,
                },
            )
        )
        page = repo.query(EventQuery(event_types=(EventType.PURCHASE,)))
        assert page.total == 1
        assert type(page.items[0]) is PurchaseEvent


# ──────────────────────────────────────────────────────────────
# Thread safety (§19)
# ──────────────────────────────────────────────────────────────
class TestThreadSafety:
    def test_concurrent_writers_no_loss(self, file_repo):
        events = [_ev(track_id=i) for i in range(200)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(file_repo.save, events))
        assert file_repo.count(EventQuery()) == 200
        stored = {e.event_id for e in file_repo.stream(EventQuery())}
        assert stored == {e.event_id for e in events}

    def test_concurrent_batches_are_atomic_and_complete(self, file_repo):
        batches = [
            [_ev(track_id=b * 10 + i) for i in range(10)] for b in range(10)
        ]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            counts = list(pool.map(file_repo.save_many, batches))
        assert sum(counts) == 100
        assert file_repo.count(EventQuery()) == 100

    def test_concurrent_readers_during_writes(self, file_repo):
        file_repo.save_many([_ev(track_id=i) for i in range(50)])

        def reader() -> int:
            return file_repo.count(EventQuery())

        def writer(i: int) -> UUID:
            return file_repo.save(_ev(track_id=1000 + i))

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(reader) for _ in range(20)]
            futures += [pool.submit(writer, i) for i in range(20)]
            results = [f.result() for f in futures]
        # No exceptions raised; all writes landed.
        assert file_repo.count(EventQuery()) == 70
        assert all(isinstance(r, (int, UUID)) for r in results)


# ──────────────────────────────────────────────────────────────
# Connection manager specifics (§6, §15)
# ──────────────────────────────────────────────────────────────
class TestConnectionManager:
    def test_memory_flag(self):
        mgr = SQLiteConnectionManager(":memory:")
        assert mgr.is_memory is True
        mgr.close()

    def test_file_flag(self, tmp_path):
        mgr = SQLiteConnectionManager(str(tmp_path / "f.db"))
        assert mgr.is_memory is False
        mgr.close()

    def test_close_is_idempotent(self, tmp_path):
        mgr = SQLiteConnectionManager(str(tmp_path / "f.db"))
        mgr.close()
        mgr.close()

    def test_connection_after_close_raises(self, tmp_path):
        mgr = SQLiteConnectionManager(str(tmp_path / "f.db"))
        mgr.close()
        with pytest.raises(StorageError):
            mgr.connection()

    def test_rejects_negative_busy_timeout(self):
        with pytest.raises(ValueError):
            SQLiteConnectionManager(":memory:", busy_timeout_ms=-1)


# ──────────────────────────────────────────────────────────────
# Constructor validation
# ──────────────────────────────────────────────────────────────
class TestConstructorValidation:
    def test_rejects_negative_max_retries(self):
        with pytest.raises(ValueError):
            SQLiteEventRepository(":memory:", max_retries=-1)

    def test_rejects_negative_backoff(self):
        with pytest.raises(ValueError):
            SQLiteEventRepository(":memory:", retry_backoff_s=-1.0)

    def test_page_type_returned(self, repo):
        repo.save(_ev())
        assert isinstance(repo.query(EventQuery()), Page)
