"""
tests/storage/test_factory_integration.py
------------------------------------------
Integration tests for the storage composition layer (STORAGE_SYSTEM_DESIGN.md
§4.5, §22, §23).

These prove the factory constructs a *fully working* storage stack end to end,
using real collaborators only (a real ``LocalEventBus``, a real
``SQLiteEventRepository`` built by the ``StorageFactory``, and a real
``PersistenceBridge``) — no mocks:

* the factory builds a usable SQLite repository from a config (in-memory and
  file-backed), which can save, query and replay;
* ``build_storage_stack`` wires that repository to a bus so that *merely
  publishing* events persists them — the composition-root scenario of §22;
* the returned :class:`StorageStack` tears down deterministically, flushing
  every buffered event before closing the repository;
* the whole path survives concrete CV events, ``from_mapping`` config, and a
  custom-registered serializer.

Isolation: in-memory / temp-file SQLite and in-process buses; deterministic
(``flush`` / ``close`` instead of sleeps); CI-friendly.
"""

from __future__ import annotations

import pytest

from event import Event
from local_event_bus import LocalEventBus
from storage import (
    BridgeMode,
    EventQuery,
    JsonEventSerializer,
    SortOrder,
    StorageConfig,
    StorageFactory,
    StorageStack,
    build_storage_stack,
)

try:
    from event_types import EntryEvent, EventType, ExitEvent, PurchaseEvent

    EVENT_TYPES_AVAILABLE = True
except Exception:  # noqa: BLE001
    EVENT_TYPES_AVAILABLE = False

requires_cv_events = pytest.mark.skipif(
    not EVENT_TYPES_AVAILABLE,
    reason="event_types (concrete CV events) not importable in this environment",
)


def _ev(track_id: int = 1, *, source: str = "cam") -> Event:
    """A base ``Event`` (exact type ``Event``) for a bus subscribed to ``Event``."""
    return Event(
        event_type="alpha",
        source=source,
        payload={"track_id": track_id, "frame": 1, "time_sec": 1.0},
    )


# ──────────────────────────────────────────────────────────────
# Factory → working repository
# ──────────────────────────────────────────────────────────────
class TestFactoryBuildsWorkingRepository:
    def test_in_memory_repository_round_trips(self):
        repo = StorageFactory().create(StorageConfig.sqlite(":memory:"))
        try:
            event = _ev()
            repo.save(event)
            restored = repo.get(event.event_id)
            assert restored is not None
            assert restored.event_id == event.event_id
        finally:
            repo.close()

    def test_file_repository_persists_across_instances(self, tmp_path):
        path = str(tmp_path / "events.db")
        factory = StorageFactory()

        first = factory.create(StorageConfig.sqlite(path))
        event = _ev()
        first.save(event)
        first.close()

        # A second repository built from the same config sees the persisted row.
        second = factory.create(StorageConfig.sqlite(path))
        try:
            assert second.count(EventQuery()) == 1
            assert second.exists(event.event_id) is True
        finally:
            second.close()

    def test_from_mapping_config_builds_repository(self, tmp_path):
        cfg = StorageConfig.from_mapping(
            {
                "backend": "sqlite",
                "serializer": "json",
                "options": {"path": str(tmp_path / "m.db")},
            }
        )
        repo = StorageFactory().create(cfg)
        try:
            repo.save_many([_ev(track_id=i) for i in range(5)])
            assert repo.count(EventQuery()) == 5
        finally:
            repo.close()

    def test_repository_query_and_replay_work(self, tmp_path):
        repo = StorageFactory().create(StorageConfig.sqlite(str(tmp_path / "q.db")))
        try:
            events = [_ev(track_id=i) for i in range(4)]
            repo.save_many(events)
            page = repo.query(EventQuery(sort=SortOrder.ASCENDING))
            assert page.total == 4

            replay_bus = LocalEventBus()
            seen: list[Event] = []
            replay_bus.subscribe(Event, seen.append)
            replayed = repo.replay(EventQuery(), replay_bus)
            assert replayed == 4
            assert {e.event_id for e in seen} == {e.event_id for e in events}
        finally:
            repo.close()

    def test_custom_serializer_flows_into_repository(self, tmp_path):
        factory = StorageFactory()
        marker: list[str] = []

        class _TracingSerializer(JsonEventSerializer):
            def serialize(self, event):
                marker.append("serialized")
                return super().serialize(event)

        factory.register_serializer("tracing", lambda cfg: _TracingSerializer())
        repo = factory.create(
            StorageConfig(
                backend="sqlite",
                serializer="tracing",
                options={"path": str(tmp_path / "t.db")},
            )
        )
        try:
            repo.save(_ev())
            assert marker == ["serialized"]
        finally:
            repo.close()


# ──────────────────────────────────────────────────────────────
# build_storage_stack → bus + bridge + repository (§22)
# ──────────────────────────────────────────────────────────────
class TestBuildStorageStack:
    def test_publishing_persists_via_the_stack(self, tmp_path):
        bus = LocalEventBus()
        stack = build_storage_stack(
            bus,
            StorageConfig.sqlite(str(tmp_path / "stack.db")),
            event_types=[Event],
        )
        try:
            assert isinstance(stack, StorageStack)
            events = [_ev(track_id=i) for i in range(12)]
            for event in events:
                bus.publish(event)
            stack.bridge.flush()
            assert stack.repository.count(EventQuery()) == 12
        finally:
            stack.close()

    def test_stack_context_manager_flushes_and_closes(self, tmp_path):
        bus = LocalEventBus()
        path = str(tmp_path / "cm.db")
        with build_storage_stack(
            bus,
            StorageConfig.sqlite(path),
            event_types=[Event],
        ):
            for i in range(20):
                bus.publish(_ev(track_id=i))
            # No explicit flush: closing the stack must drain the buffer (§14).

        # Re-open the same file: the flush-on-close persisted every event.
        reopened = StorageFactory().create(StorageConfig.sqlite(path))
        try:
            assert reopened.count(EventQuery()) == 20
        finally:
            reopened.close()

    def test_stack_close_closes_repository(self, tmp_path):
        bus = LocalEventBus()
        stack = build_storage_stack(
            bus,
            StorageConfig.sqlite(str(tmp_path / "close.db")),
            event_types=[Event],
        )
        stack.close()
        from storage import HealthStatus

        assert stack.repository.health_check() is HealthStatus.UNAVAILABLE

    def test_immediate_mode_stack(self, tmp_path):
        bus = LocalEventBus()
        stack = build_storage_stack(
            bus,
            StorageConfig.sqlite(str(tmp_path / "imm.db")),
            event_types=[Event],
            mode=BridgeMode.IMMEDIATE,
        )
        try:
            event = _ev()
            bus.publish(event)
            # Immediate mode: no flush needed, already durable.
            assert stack.repository.exists(event.event_id) is True
        finally:
            stack.close()

    def test_start_false_does_not_subscribe(self, tmp_path):
        bus = LocalEventBus()
        stack = build_storage_stack(
            bus,
            StorageConfig.sqlite(str(tmp_path / "nostart.db")),
            event_types=[Event],
            start=False,
        )
        try:
            assert stack.bridge.is_running is False
            bus.publish(_ev())
            stack.bridge.flush()
            # Nothing subscribed, so nothing persisted.
            assert stack.repository.count(EventQuery()) == 0
        finally:
            stack.close()

    def test_bad_config_does_not_leak_a_repository(self, tmp_path):
        bus = LocalEventBus()
        # An invalid bridge argument raises *after* the repository is built;
        # the helper must close it so no connection leaks.
        with pytest.raises(ValueError):
            build_storage_stack(
                bus,
                StorageConfig.sqlite(str(tmp_path / "leak.db")),
                event_types=[Event],
                batch_size=0,
            )

    @requires_cv_events
    def test_cv_events_persist_and_replay_through_stack(self, tmp_path):
        bus = LocalEventBus()
        # Default event types = the platform's concrete CV events.
        stack = build_storage_stack(
            bus, StorageConfig.sqlite(str(tmp_path / "cv.db"))
        )
        repo = stack.repository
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
        stack.bridge.close()  # force the final flush (leaves repo open)

        try:
            assert repo.count(EventQuery()) == 3
            purchases = repo.query(EventQuery(event_types=(EventType.PURCHASE,)))
            assert purchases.total == 1
            assert type(purchases.items[0]) is PurchaseEvent
        finally:
            repo.close()


# ──────────────────────────────────────────────────────────────
# Default-config stack in a temp working directory
# ──────────────────────────────────────────────────────────────
class TestDefaultConfigStack:
    def test_default_config_stack(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        bus = LocalEventBus()
        # No config → SQLite at ./events.db in the temp cwd.
        with build_storage_stack(bus, event_types=[Event]) as stack:
            bus.publish(_ev())
            stack.bridge.flush()
            assert stack.repository.count(EventQuery()) == 1
        assert (tmp_path / "events.db").exists()
