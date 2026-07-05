"""
tests/storage/test_persistence_bridge.py
-----------------------------------------
Unit and integration tests for the ``PersistenceBridge`` (STORAGE_SYSTEM_DESIGN
.md §4.4, §12, §14, §16, §19, §22, §23).

Layered per the design's testing strategy (§23 "Bridge tests"):

* **Construction / validation** — argument checks, type resolution.
* **Forwarding** — every published event is persisted, in both immediate and
  batched modes; ordering is preserved.
* **Failure isolation** — a repository error never breaks the pipeline; a
  whole-batch failure falls back to isolated per-event writes so batch-mates are
  not lost; ``on_error`` is notified.
* **Idempotency** — re-published events do not duplicate.
* **Lifecycle** — start/close idempotency, forced flush on close, the bridge
  never closes the injected repository, no restart after close, context manager.
* **Subscription** — subscribes to exactly the configured types and unsubscribes
  on close.
* **Concurrency / backpressure** — concurrent publishers lose nothing; a bounded
  queue applies backpressure without dropping events.
* **Integration** — a real ``LocalEventBus`` + ``SQLiteEventRepository``:
  publishing concrete CV events automatically persists them, and they are
  retrievable and replayable.

Isolation: in-memory / temp-file SQLite and in-process buses; no real cameras or
video. Deterministic (``flush`` / ``close`` are used instead of sleeps for
ordering assertions), fast and CI-friendly.
"""

from __future__ import annotations

import concurrent.futures
import threading
import time
from typing import Optional
from uuid import UUID

import pytest

from event import Event
from event_bus import EventBus
from local_event_bus import LocalEventBus
from storage import (
    BridgeMode,
    BridgeStats,
    EventQuery,
    PersistenceBridge,
    SQLiteEventRepository,
    WriteError,
)
from storage.bridge.persistence_bridge import default_bridge_event_types
from storage.ports.event_repository import EventRepository, HealthStatus
from storage.ports.query import Page

try:
    from event_types import EntryEvent, EventType, ExitEvent, PurchaseEvent

    EVENT_TYPES_AVAILABLE = True
except Exception:  # noqa: BLE001
    EVENT_TYPES_AVAILABLE = False

requires_cv_events = pytest.mark.skipif(
    not EVENT_TYPES_AVAILABLE,
    reason="event_types (concrete CV events) not importable in this environment",
)


# ──────────────────────────────────────────────────────────────
# Helpers / test doubles
# ──────────────────────────────────────────────────────────────
def _ev(track_id: int = 1, *, source: str = "cam") -> Event:
    """A base ``Event`` (exact type ``Event``) so a bus subscribed to ``Event``
    dispatches it, without triggering CV payload validation."""
    return Event(
        event_type="alpha",
        source=source,
        payload={"track_id": track_id, "frame": 1, "time_sec": 1.0},
    )


class _FakeRepository(EventRepository):
    """
    Controllable in-memory repository for exercising the bridge.

    * Records the order in which events were durably written (``saved``).
    * ``fail_ids`` makes ``save`` raise for those ids, and ``save_many`` raise
      (all-or-nothing) for any batch that contains one — modelling the real
      atomic-batch + per-event-fallback contract.
    * ``save_delay_s`` slows writes to force queue backpressure in tests.
    """

    def __init__(
        self,
        *,
        fail_ids: Optional[set[UUID]] = None,
        save_delay_s: float = 0.0,
    ) -> None:
        self._store: dict[UUID, Event] = {}
        self.saved: list[Event] = []
        self._lock = threading.Lock()
        self.fail_ids = set(fail_ids or ())
        self.save_delay_s = save_delay_s
        self.save_calls = 0
        self.save_many_calls = 0
        self.closed = False

    def save(self, event: Event) -> UUID:
        if self.save_delay_s:
            time.sleep(self.save_delay_s)
        with self._lock:
            self.save_calls += 1
        if event.event_id in self.fail_ids:
            raise WriteError("save boom")
        with self._lock:
            if event.event_id not in self._store:
                self._store[event.event_id] = event
                self.saved.append(event)
        return event.event_id

    def save_many(self, events) -> int:
        materialized = list(events)
        if self.save_delay_s:
            time.sleep(self.save_delay_s)
        with self._lock:
            self.save_many_calls += 1
        # All-or-nothing: abort the whole batch if any event is poisoned.
        for event in materialized:
            if event.event_id in self.fail_ids:
                raise WriteError("save_many boom")
        written = 0
        with self._lock:
            for event in materialized:
                if event.event_id not in self._store:
                    self._store[event.event_id] = event
                    self.saved.append(event)
                    written += 1
        return written

    def get(self, event_id: UUID) -> Optional[Event]:
        with self._lock:
            return self._store.get(event_id)

    def exists(self, event_id: UUID) -> bool:
        with self._lock:
            return event_id in self._store

    def query(self, query: EventQuery) -> Page[Event]:
        with self._lock:
            return Page(items=list(self._store.values()), total=len(self._store))

    def stream(self, query: EventQuery):
        with self._lock:
            snapshot = list(self._store.values())
        yield from snapshot

    def count(self, query: EventQuery) -> int:
        with self._lock:
            return len(self._store)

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


def _wait_for(predicate, timeout: float = 2.0) -> bool:
    """Poll ``predicate`` until true or timeout; returns whether it became true."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


# ──────────────────────────────────────────────────────────────
# Construction & validation
# ──────────────────────────────────────────────────────────────
class TestConstruction:
    def test_rejects_empty_event_types(self):
        with pytest.raises(ValueError):
            PersistenceBridge(
                LocalEventBus(), _FakeRepository(), event_types=[]
            )

    def test_rejects_non_event_types(self):
        with pytest.raises(TypeError):
            PersistenceBridge(
                LocalEventBus(), _FakeRepository(), event_types=[int]
            )

    def test_rejects_bad_batch_size(self):
        with pytest.raises(ValueError):
            PersistenceBridge(
                LocalEventBus(),
                _FakeRepository(),
                event_types=[Event],
                batch_size=0,
            )

    def test_rejects_bad_flush_interval(self):
        with pytest.raises(ValueError):
            PersistenceBridge(
                LocalEventBus(),
                _FakeRepository(),
                event_types=[Event],
                flush_interval_s=0.0,
            )

    def test_rejects_negative_queue_maxsize(self):
        with pytest.raises(ValueError):
            PersistenceBridge(
                LocalEventBus(),
                _FakeRepository(),
                event_types=[Event],
                queue_maxsize=-1,
            )

    def test_exposes_mode_and_types(self):
        bridge = PersistenceBridge(
            LocalEventBus(),
            _FakeRepository(),
            event_types=[Event],
            mode=BridgeMode.IMMEDIATE,
        )
        assert bridge.mode is BridgeMode.IMMEDIATE
        assert bridge.event_types == (Event,)
        assert bridge.is_running is False


# ──────────────────────────────────────────────────────────────
# Immediate mode forwarding (§12)
# ──────────────────────────────────────────────────────────────
class TestImmediateMode:
    def test_publish_persists_synchronously(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        bridge = PersistenceBridge(
            bus, repo, event_types=[Event], mode=BridgeMode.IMMEDIATE
        )
        bridge.start()
        event = _ev()
        bus.publish(event)
        # No thread, no flush needed: the write already happened inline.
        assert repo.exists(event.event_id) is True
        assert bridge.stats() == BridgeStats(received=1, persisted=1, failed=0)
        bridge.close()

    def test_preserves_order(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        bridge = PersistenceBridge(
            bus, repo, event_types=[Event], mode=BridgeMode.IMMEDIATE
        )
        bridge.start()
        events = [_ev(track_id=i) for i in range(20)]
        for event in events:
            bus.publish(event)
        assert [e.event_id for e in repo.saved] == [e.event_id for e in events]
        bridge.close()


# ──────────────────────────────────────────────────────────────
# Batched mode forwarding (§12, §14)
# ──────────────────────────────────────────────────────────────
class TestBatchedMode:
    def test_publish_persists_after_flush(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        with PersistenceBridge(bus, repo, event_types=[Event]) as bridge:
            events = [_ev(track_id=i) for i in range(10)]
            for event in events:
                bus.publish(event)
            bridge.flush()
            assert repo.count(EventQuery()) == 10
            assert bridge.stats().persisted == 10

    def test_preserves_order_across_batches(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        with PersistenceBridge(
            bus, repo, event_types=[Event], batch_size=7
        ) as bridge:
            events = [_ev(track_id=i) for i in range(50)]
            for event in events:
                bus.publish(event)
            bridge.flush()
        assert [e.event_id for e in repo.saved] == [e.event_id for e in events]

    def test_uses_batch_writes(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        with PersistenceBridge(
            bus, repo, event_types=[Event], batch_size=100
        ) as bridge:
            for i in range(30):
                bus.publish(_ev(track_id=i))
            bridge.flush()
        # A batched flush must use save_many, not 30 individual saves.
        assert repo.save_many_calls >= 1
        assert repo.save_calls == 0
        assert repo.count(EventQuery()) == 30

    def test_time_trigger_flushes_without_close(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        bridge = PersistenceBridge(
            bus,
            repo,
            event_types=[Event],
            batch_size=1000,
            flush_interval_s=0.05,
        )
        bridge.start()
        bus.publish(_ev())
        # Fewer events than batch_size: only the time trigger can flush them.
        assert _wait_for(lambda: repo.count(EventQuery()) == 1)
        bridge.close()


# ──────────────────────────────────────────────────────────────
# Idempotency (§12)
# ──────────────────────────────────────────────────────────────
class TestIdempotency:
    def test_duplicate_publications_do_not_duplicate(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        with PersistenceBridge(bus, repo, event_types=[Event]) as bridge:
            event = _ev()
            bus.publish(event)
            bus.publish(event)
            bridge.flush()
        assert repo.count(EventQuery()) == 1


# ──────────────────────────────────────────────────────────────
# Failure isolation (§16)
# ──────────────────────────────────────────────────────────────
class TestFailureIsolation:
    def test_immediate_failure_does_not_break_pipeline(self):
        bus = LocalEventBus()
        bad = _ev(track_id=99)
        repo = _FakeRepository(fail_ids={bad.event_id})
        errors: list[tuple[UUID, str]] = []
        bridge = PersistenceBridge(
            bus,
            repo,
            event_types=[Event],
            mode=BridgeMode.IMMEDIATE,
            on_error=lambda e, err: errors.append((e.event_id, str(err))),
        )
        bridge.start()
        # Publishing the failing event must not raise to the producer.
        bus.publish(bad)
        good = _ev(track_id=1)
        bus.publish(good)
        assert repo.exists(good.event_id) is True
        assert repo.exists(bad.event_id) is False
        assert bridge.stats() == BridgeStats(received=2, persisted=1, failed=1)
        assert errors and errors[0][0] == bad.event_id
        bridge.close()

    def test_batch_failure_falls_back_to_isolated_writes(self):
        bus = LocalEventBus()
        good1 = _ev(track_id=1)
        bad = _ev(track_id=2)
        good2 = _ev(track_id=3)
        repo = _FakeRepository(fail_ids={bad.event_id})
        errors: list[UUID] = []
        with PersistenceBridge(
            bus,
            repo,
            event_types=[Event],
            batch_size=100,
            on_error=lambda e, err: errors.append(e.event_id),
        ) as bridge:
            for event in (good1, bad, good2):
                bus.publish(event)
            bridge.flush()
        # The poisoned event aborts save_many; the fallback still persists its
        # healthy batch-mates and isolates the failure to the bad event.
        assert repo.exists(good1.event_id) is True
        assert repo.exists(good2.event_id) is True
        assert repo.exists(bad.event_id) is False
        assert errors == [bad.event_id]
        assert bridge.stats().failed == 1

    def test_faulty_on_error_callback_is_swallowed(self):
        bus = LocalEventBus()
        bad = _ev()
        repo = _FakeRepository(fail_ids={bad.event_id})

        def boom(_event, _error):
            raise RuntimeError("callback exploded")

        bridge = PersistenceBridge(
            bus,
            repo,
            event_types=[Event],
            mode=BridgeMode.IMMEDIATE,
            on_error=boom,
        )
        bridge.start()
        # Must not propagate even though the callback itself raises.
        bus.publish(bad)
        assert bridge.stats().failed == 1
        bridge.close()


# ──────────────────────────────────────────────────────────────
# Lifecycle (§14, §17, §22)
# ──────────────────────────────────────────────────────────────
class TestLifecycle:
    def test_start_is_idempotent(self):
        bus = LocalEventBus()
        bridge = PersistenceBridge(bus, _FakeRepository(), event_types=[Event])
        bridge.start()
        bridge.start()
        # Subscribed exactly once despite two start calls.
        assert bus.get_subscribers(Event) == [bridge._handle]
        bridge.close()

    def test_close_is_idempotent(self):
        bridge = PersistenceBridge(
            LocalEventBus(), _FakeRepository(), event_types=[Event]
        )
        bridge.start()
        bridge.close()
        bridge.close()

    def test_close_flushes_remaining_events(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        bridge = PersistenceBridge(
            bus, repo, event_types=[Event], flush_interval_s=5.0
        )
        bridge.start()
        events = [_ev(track_id=i) for i in range(25)]
        for event in events:
            bus.publish(event)
        # No explicit flush: close must force-drain the buffer (§14/§17).
        bridge.close()
        assert repo.count(EventQuery()) == 25

    def test_close_does_not_close_repository(self):
        repo = _FakeRepository()
        bridge = PersistenceBridge(
            LocalEventBus(), repo, event_types=[Event]
        )
        bridge.start()
        bridge.close()
        assert repo.closed is False

    def test_unsubscribes_on_close(self):
        bus = LocalEventBus()
        bridge = PersistenceBridge(bus, _FakeRepository(), event_types=[Event])
        bridge.start()
        assert bus.get_subscribers(Event) == [bridge._handle]
        bridge.close()
        assert bus.get_subscribers(Event) == []

    def test_events_after_close_are_not_persisted(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        bridge = PersistenceBridge(bus, repo, event_types=[Event])
        bridge.start()
        bridge.close()
        # After unsubscribe the bridge is no longer a subscriber, so nothing new
        # is forwarded (and no exception is raised on publish).
        bus.publish(_ev())
        assert repo.count(EventQuery()) == 0

    def test_cannot_restart_after_close(self):
        bridge = PersistenceBridge(
            LocalEventBus(), _FakeRepository(), event_types=[Event]
        )
        bridge.start()
        bridge.close()
        with pytest.raises(RuntimeError):
            bridge.start()

    def test_is_running_transitions(self):
        bridge = PersistenceBridge(
            LocalEventBus(), _FakeRepository(), event_types=[Event]
        )
        assert bridge.is_running is False
        bridge.start()
        assert bridge.is_running is True
        bridge.close()
        assert bridge.is_running is False


# ──────────────────────────────────────────────────────────────
# Subscription surface (§22)
# ──────────────────────────────────────────────────────────────
class TestSubscription:
    def test_subscribes_only_to_configured_types(self):
        bus = LocalEventBus()

        class OtherEvent(Event):
            pass

        bridge = PersistenceBridge(bus, _FakeRepository(), event_types=[Event])
        bridge.start()
        assert bus.get_subscribers(Event) == [bridge._handle]
        assert bus.get_subscribers(OtherEvent) == []
        bridge.close()

    def test_default_event_types_helper(self):
        types = default_bridge_event_types()
        if EVENT_TYPES_AVAILABLE:
            assert EntryEvent in types
            assert ExitEvent in types
            assert PurchaseEvent in types
        else:
            assert types == ()


# ──────────────────────────────────────────────────────────────
# Concurrency & backpressure (§14, §19)
# ──────────────────────────────────────────────────────────────
class TestConcurrencyAndBackpressure:
    def test_concurrent_publishers_lose_nothing(self):
        bus = LocalEventBus()
        repo = _FakeRepository()
        events = [_ev(track_id=i) for i in range(300)]
        with PersistenceBridge(
            bus, repo, event_types=[Event], batch_size=32
        ) as bridge:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(bus.publish, events))
            bridge.flush()
        stored = {e.event_id for e in repo.stream(EventQuery())}
        assert stored == {e.event_id for e in events}
        assert repo.count(EventQuery()) == 300

    def test_bounded_queue_applies_backpressure_without_loss(self):
        bus = LocalEventBus()
        # A slow writer + a tiny queue forces the publisher to block (§14),
        # but no event may be dropped.
        repo = _FakeRepository(save_delay_s=0.002)
        with PersistenceBridge(
            bus,
            repo,
            event_types=[Event],
            batch_size=4,
            queue_maxsize=2,
        ) as bridge:
            events = [_ev(track_id=i) for i in range(60)]
            for event in events:
                bus.publish(event)
            bridge.flush()
        assert repo.count(EventQuery()) == 60


# ──────────────────────────────────────────────────────────────
# Integration: real EventBus + real SQLite repository (§22, §23)
# ──────────────────────────────────────────────────────────────
class TestIntegrationWithSQLite:
    def test_publishing_base_events_persists_them(self, tmp_path):
        bus = LocalEventBus()
        repo = SQLiteEventRepository(str(tmp_path / "events.db"))
        try:
            with PersistenceBridge(bus, repo, event_types=[Event]) as bridge:
                events = [_ev(track_id=i) for i in range(15)]
                for event in events:
                    bus.publish(event)
                bridge.flush()
            # Persisted automatically, purely by publishing on the bus.
            assert repo.count(EventQuery()) == 15
            for event in events:
                stored = repo.get(event.event_id)
                assert stored is not None
                assert stored.event_id == event.event_id
        finally:
            repo.close()

    @requires_cv_events
    def test_publishing_cv_events_persists_and_replays(self, tmp_path):
        bus = LocalEventBus()
        repo = SQLiteEventRepository(str(tmp_path / "cv_events.db"))
        try:
            bridge = PersistenceBridge(bus, repo)  # default CV event types
            bridge.start()
            entry = EntryEvent(
                source="entrance_camera",
                payload={"track_id": 1, "frame": 1, "time_sec": 1.0},
            )
            exit_ = ExitEvent(
                source="entrance_camera",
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
            for event in (entry, exit_, purchase):
                bus.publish(event)
            bridge.close()  # forces the final flush

            assert repo.count(EventQuery()) == 3
            got_purchase = repo.query(
                EventQuery(event_types=(EventType.PURCHASE,))
            )
            assert got_purchase.total == 1
            assert type(got_purchase.items[0]) is PurchaseEvent

            # Replay the persisted events onto a fresh bus and confirm identity.
            replay_bus = LocalEventBus()
            seen: list[Event] = []
            replay_bus.subscribe(EntryEvent, seen.append)
            replay_bus.subscribe(ExitEvent, seen.append)
            replay_bus.subscribe(PurchaseEvent, seen.append)
            replayed = repo.replay(EventQuery(), replay_bus)
            assert replayed == 3
            assert {e.event_id for e in seen} == {
                entry.event_id,
                exit_.event_id,
                purchase.event_id,
            }
        finally:
            repo.close()

    def test_bridge_survives_repository_outage(self, tmp_path):
        """A closed repository (storage down) must not break publishing (§16)."""
        bus = LocalEventBus()
        repo = SQLiteEventRepository(str(tmp_path / "down.db"))
        repo.close()  # simulate storage being unavailable
        bridge = PersistenceBridge(
            bus, repo, event_types=[Event], mode=BridgeMode.IMMEDIATE
        )
        bridge.start()
        # The producer keeps running even though every write fails.
        bus.publish(_ev())
        bus.publish(_ev(track_id=2))
        assert bridge.stats().failed == 2
        bridge.close()
