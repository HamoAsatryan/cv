"""
tests/analytics/test_realtime_integration.py
--------------------------------------------
Integration tests for the realtime milestone against the *real* Event System and
Storage System (no mocks): a ``LocalEventBus``, a ``SQLiteEventRepository``, and
the ``PersistenceBridge``.

These prove the end-to-end composition-root scenario:

* the realtime engine attaches to the same ``LocalEventBus`` the producers
  publish on and maintains a live view as events flow (STORAGE §24.9
  "read-model / projection hooks");
* it coexists with the ``PersistenceBridge`` on the same bus — every published
  event is both persisted to SQLite *and* reflected in the live snapshot, with
  the two systems fully decoupled;
* the engine can be bootstrapped by replaying persisted history from a real
  ``SQLiteEventRepository`` through the ``EventRepository`` abstraction;
* the realtime snapshot equals the batch analytics computed over the same
  persisted events (proving the realtime layer reuses, and does not diverge
  from, the delivered calculations);
* running realtime analytics never mutates the store (Storage remains
  unchanged).

Isolation: in-memory / temp-file SQLite; deterministic and CI-friendly.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from analytics import (
    AnalyticsEngine,
    AnalyticsWindow,
    build_realtime_analytics,
)
from local_event_bus import LocalEventBus
from storage import (
    BridgeMode,
    EventQuery,
    SQLiteEventRepository,
    StorageConfig,
    StorageFactory,
    build_storage_stack,
)

try:
    from event_types import EntryEvent, ExitEvent, PurchaseEvent

    EVENT_TYPES_AVAILABLE = True
except Exception:  # noqa: BLE001
    EVENT_TYPES_AVAILABLE = False

requires_cv_events = pytest.mark.skipif(
    not EVENT_TYPES_AVAILABLE,
    reason="event_types (concrete CV events) not importable in this environment",
)

pytestmark = requires_cv_events

BASE_TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _base_payload(**extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"track_id": 1, "frame": 1, "time_sec": 1.0}
    payload.update(extra)
    return payload


def _entry(
    *, track_id: int = 1, zone: str = "entrance", source: str = "entrance_camera"
) -> "EntryEvent":
    return EntryEvent(
        source=source, payload=_base_payload(track_id=track_id, zone=zone)
    )


def _purchase(
    *,
    track_id: int = 1,
    zone: str = "cashier",
    cashier_seconds: float = 8.0,
    source: str = "indoor_camera",
) -> "PurchaseEvent":
    return PurchaseEvent(
        source=source,
        payload=_base_payload(
            track_id=track_id, zone=zone, cashier_seconds=cashier_seconds
        ),
    )


def _exit(*, track_id: int = 1, source: str = "entrance_camera") -> "ExitEvent":
    return ExitEvent(source=source, payload=_base_payload(track_id=track_id))


@pytest.fixture
def bus() -> LocalEventBus:
    return LocalEventBus()


@pytest.fixture
def repo():
    repository = SQLiteEventRepository(":memory:")
    try:
        yield repository
    finally:
        repository.close()


# ──────────────────────────────────────────────────────────────
# Live over the real bus
# ──────────────────────────────────────────────────────────────
class TestLiveOverBus:
    def test_live_metrics_end_to_end(self, bus):
        engine = build_realtime_analytics(bus, start=True)
        try:
            bus.publish(_entry(track_id=1))
            bus.publish(_entry(track_id=2))
            bus.publish(_purchase(track_id=1, cashier_seconds=10.0))
            snap = engine.snapshot()
            assert snap.visitor_count == 2
            assert snap.purchase_count == 1
            assert snap.conversion_rate == pytest.approx(0.5)
            cashier = snap.zones.zone("cashier")
            assert cashier is not None
            assert cashier.purchase_count == 1
            assert snap.dwell.sample_count == 1
            assert snap.dwell.average_seconds == pytest.approx(10.0)
        finally:
            engine.close()

    def test_default_subscribes_to_cv_types(self, bus):
        engine = build_realtime_analytics(bus, start=True)
        try:
            assert bus.get_subscribers(EntryEvent)
            assert bus.get_subscribers(PurchaseEvent)
            assert bus.get_subscribers(ExitEvent)
        finally:
            engine.close()


# ──────────────────────────────────────────────────────────────
# Coexistence with the PersistenceBridge (persist + live, decoupled)
# ──────────────────────────────────────────────────────────────
class TestWithPersistenceBridge:
    def test_persist_and_live_together(self, bus, repo):
        stack = build_storage_stack(
            bus,
            factory=_factory_for(repo),
            mode=BridgeMode.IMMEDIATE,
        )
        engine = build_realtime_analytics(bus, repository=repo, start=True)
        try:
            bus.publish(_entry(track_id=1))
            bus.publish(_entry(track_id=2))
            bus.publish(_purchase(track_id=1))
            stack.bridge.flush()

            # Storage received every event.
            assert repo.count(EventQuery()) == 3
            # The live engine independently observed the same events.
            snap = engine.snapshot()
            assert snap.processed_events == 3
            assert snap.visitor_count == 2
            assert snap.purchase_count == 1
        finally:
            engine.close()
            stack.bridge.close()

    def test_realtime_matches_batch(self, bus, repo):
        stack = build_storage_stack(
            bus, factory=_factory_for(repo), mode=BridgeMode.IMMEDIATE
        )
        engine = build_realtime_analytics(bus, repository=repo, start=True)
        try:
            for tid in range(1, 6):
                bus.publish(_entry(track_id=tid))
            bus.publish(_purchase(track_id=1, cashier_seconds=5.0))
            bus.publish(_purchase(track_id=2, cashier_seconds=7.0))
            stack.bridge.flush()

            live = engine.snapshot()
            batch = AnalyticsEngine(repo)
            # Realtime reuses the same calculations, so results must agree.
            assert (
                live.conversion_rate
                == pytest.approx(batch.conversion.conversion_rate().conversion_rate)
            )
            assert (
                live.dwell.average_seconds
                == pytest.approx(batch.dwell_time.dwell_time().average_seconds)
            )
            batch_cashier = batch.zone.zone_report().zone("cashier")
            live_cashier = live.zones.zone("cashier")
            assert batch_cashier is not None and live_cashier is not None
            assert live_cashier.purchase_count == batch_cashier.purchase_count
        finally:
            engine.close()
            stack.bridge.close()


# ──────────────────────────────────────────────────────────────
# Replay bootstrap from a real SQLite repository
# ──────────────────────────────────────────────────────────────
class TestBootstrapFromSQLite:
    def test_bootstrap_from_persisted_history(self, bus, repo):
        repo.save_many([_entry(track_id=1), _entry(track_id=2), _purchase()])
        engine = build_realtime_analytics(bus, repository=repo)
        ingested = engine.bootstrap()
        assert ingested == 3
        snap = engine.snapshot()
        assert snap.visitor_count == 2
        assert snap.purchase_count == 1

    def test_bootstrap_then_go_live(self, bus, repo):
        repo.save(_entry(track_id=1))
        engine = build_realtime_analytics(bus, repository=repo, start=True)
        try:
            engine.bootstrap()
            bus.publish(_entry(track_id=2))
            assert engine.snapshot().visitor_count == 2
        finally:
            engine.close()

    def test_bootstrap_window(self, bus, repo):
        repo.save(
            EntryEvent(
                source="entrance_camera",
                payload=_base_payload(track_id=1, zone="a"),
                timestamp=BASE_TS,
            )
        )
        repo.save(
            EntryEvent(
                source="entrance_camera",
                payload=_base_payload(track_id=2, zone="b"),
                timestamp=BASE_TS + timedelta(hours=3),
            )
        )
        engine = build_realtime_analytics(bus, repository=repo)
        engine.bootstrap(
            AnalyticsWindow(
                time_from=BASE_TS, time_to=BASE_TS + timedelta(hours=1)
            )
        )
        assert engine.snapshot().visitor_count == 1

    def test_persists_across_reopen(self, bus, tmp_path):
        path = str(tmp_path / "events.db")
        first = SQLiteEventRepository(path)
        first.save_many([_entry(track_id=1), _entry(track_id=2)])
        first.close()

        second = SQLiteEventRepository(path)
        try:
            engine = build_realtime_analytics(bus, repository=second)
            engine.bootstrap()
            assert engine.snapshot().visitor_count == 2
        finally:
            second.close()


# ──────────────────────────────────────────────────────────────
# Storage remains unchanged
# ──────────────────────────────────────────────────────────────
class TestStorageUnchanged:
    def test_realtime_does_not_mutate_store(self, bus, repo):
        repo.save_many([_entry(track_id=1), _purchase(track_id=1)])
        before = repo.count(EventQuery())
        engine = build_realtime_analytics(bus, repository=repo)
        engine.bootstrap()
        engine.snapshot()
        engine.snapshot(AnalyticsWindow(sources=("indoor_camera",)))
        assert repo.count(EventQuery()) == before

    def test_engine_realtime_over_factory_repository(self, bus):
        repository = StorageFactory().create(StorageConfig.sqlite(":memory:"))
        try:
            repository.save_many([_entry(track_id=1), _entry(track_id=2)])
            engine = AnalyticsEngine(repository)
            rt = engine.realtime(bus)
            rt.bootstrap()
            assert rt.snapshot().visitor_count == 2
        finally:
            repository.close()


# ──────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────
def _factory_for(repo: SQLiteEventRepository) -> StorageFactory:
    """A StorageFactory whose 'sqlite' backend returns the given repo instance.

    Lets ``build_storage_stack`` wire a bridge to the *same* in-memory repository
    the test reads from (a fresh ``:memory:`` connection would be a different
    database).
    """
    factory = StorageFactory()
    factory.register_backend("sqlite", lambda config, serializer: repo)
    return factory
