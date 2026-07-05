"""
tests/composition/test_platform_integration.py
------------------------------------------------
Integration tests for the platform **composition root**
(:class:`composition.RetailIntelligencePlatform`).

These prove the full pipeline the architecture intends is wired correctly and
works end to end, using real collaborators only (a real ``LocalEventBus``, a
real ``SQLiteEventRepository`` + ``PersistenceBridge``, the real Analytics
Engine, Dashboard, Business Rule Engine, and Recommendation Engine) — no mocks:

    Camera Processing → EventBus → Storage → Analytics
        → Dashboard / Business Rules → Recommendations

Camera processing is simulated by publishing the platform's concrete CV events
onto the composition root's own event bus; every downstream subsystem is reached
purely through the composition root's public accessors and its
:meth:`~composition.RetailIntelligencePlatform.analyze` orchestration.

The suite also exercises the composition root's lifecycle contract (clean
startup, graceful shutdown that flushes buffered events, idempotency, guarded
accessors) and its configuration-driven subsystem enable/disable.

Isolation: in-memory / temp-file SQLite and in-process buses; deterministic
(immediate mode or explicit flush/close instead of sleeps); CI-friendly.
"""

from __future__ import annotations

import pytest

from analytics import AnalyticsWindow
from composition import (
    PlatformAnalysis,
    PlatformConfigurationError,
    PlatformLifecycleError,
    RetailIntelligencePlatform,
    SubsystemToggles,
    build_platform,
)
from composition.config import PlatformConfig
from event_types import EntryEvent, PurchaseEvent
from storage import BridgeMode, EventQuery, StorageConfig, StorageFactory


# ──────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────
def _entry(track_id: int, *, zone: str = "cashier") -> EntryEvent:
    return EntryEvent(
        source="entrance_camera",
        payload={
            "track_id": track_id,
            "frame": track_id,
            "time_sec": float(track_id),
            "zone": zone,
        },
    )


def _purchase(track_id: int, *, cashier_seconds: float = 6.0) -> PurchaseEvent:
    return PurchaseEvent(
        source="indoor_camera",
        payload={
            "track_id": track_id,
            "frame": track_id,
            "time_sec": float(track_id),
            "cashier_seconds": cashier_seconds,
            "zone": "cashier",
        },
    )


def _immediate_memory_config(**toggles: bool) -> PlatformConfig:
    """A deterministic in-memory, immediate-write platform config."""
    return PlatformConfig(
        toggles=SubsystemToggles(**toggles) if toggles else SubsystemToggles(),
        storage=StorageConfig.sqlite(":memory:"),
        bridge_mode=BridgeMode.IMMEDIATE,
    )


@pytest.fixture
def platform() -> RetailIntelligencePlatform:
    """A fully-enabled, started, in-memory platform (immediate persistence)."""
    p = RetailIntelligencePlatform(_immediate_memory_config()).start()
    try:
        yield p
    finally:
        p.close()


def _feed_congested_store(p: RetailIntelligencePlatform) -> None:
    """Simulate the camera pipeline: 10 visitors funnelled through cashier."""
    for i in range(1, 11):
        p.event_bus.publish(_entry(i))


# ──────────────────────────────────────────────────────────────
# Full pipeline
# ──────────────────────────────────────────────────────────────
class TestFullPipeline:
    def test_publishing_flows_through_every_layer(
        self, platform: RetailIntelligencePlatform
    ) -> None:
        _feed_congested_store(platform)

        # Storage: every published CV event was persisted through the bridge.
        assert platform.repository.count(EventQuery()) == 10

        # Analytics: the conversion reader derives metrics over that storage.
        conversion = platform.analytics.conversion.conversion_rate()
        assert conversion.visitors == 10
        assert conversion.purchases == 0
        assert conversion.conversion_rate == 0.0

        # Dashboard: aggregates the analytics reports into one snapshot.
        snapshot = platform.dashboard.snapshot(AnalyticsWindow())
        assert snapshot.conversion is not None
        assert snapshot.conversion.visitors == 10

        # Business rules: evaluate the analytics into findings.
        evaluation = platform.rule_engine.evaluate(AnalyticsWindow())
        assert evaluation.is_triggered

        # Recommendations: transform the evaluation into actions.
        report = platform.recommendation_engine.recommend(
            evaluation, snapshot=snapshot
        )
        assert not report.is_empty

    def test_analyze_orchestrates_the_read_side(
        self, platform: RetailIntelligencePlatform
    ) -> None:
        _feed_congested_store(platform)

        result = platform.analyze()
        assert isinstance(result, PlatformAnalysis)
        assert result.snapshot is not None
        assert result.evaluation is not None
        assert result.report is not None

        # The recommendation report only cites rules the evaluation produced —
        # proof that analyze() reuses one subsystem's output as the next's input.
        assert result.evaluation.is_triggered
        assert not result.report.is_empty
        evaluated = {r.rule_id for r in result.evaluation.results}
        for rec in result.report.recommendations:
            assert set(rec.supporting_rule_ids).issubset(evaluated)

    def test_purchases_move_the_conversion_metric(
        self, platform: RetailIntelligencePlatform
    ) -> None:
        for i in range(1, 5):
            platform.event_bus.publish(_entry(i, zone="aisle"))
        platform.event_bus.publish(_purchase(1))
        platform.event_bus.publish(_purchase(2))

        conversion = platform.analytics.conversion.conversion_rate()
        assert conversion.visitors == 4
        assert conversion.purchases == 2
        assert conversion.conversion_rate == pytest.approx(0.5)


# ──────────────────────────────────────────────────────────────
# Lifecycle
# ──────────────────────────────────────────────────────────────
class TestLifecycle:
    def test_graceful_shutdown_flushes_batched_events(self, tmp_path) -> None:
        path = str(tmp_path / "events.db")
        config = PlatformConfig(storage=StorageConfig.sqlite(path))

        # Default (batched) bridge: closing the platform must drain and flush
        # every buffered event before closing the repository (no lost events).
        with RetailIntelligencePlatform(config).start() as p:
            for i in range(1, 21):
                p.event_bus.publish(_entry(i))
            # No explicit flush — rely on graceful shutdown to persist.

        reopened = StorageFactory().create(StorageConfig.sqlite(path))
        try:
            assert reopened.count(EventQuery()) == 20
        finally:
            reopened.close()

    def test_start_is_idempotent(self) -> None:
        p = RetailIntelligencePlatform(_immediate_memory_config()).start()
        try:
            assert p.start() is p
            assert p.is_running is True
        finally:
            p.close()

    def test_close_is_idempotent(self) -> None:
        p = RetailIntelligencePlatform(_immediate_memory_config()).start()
        p.close()
        p.close()
        assert p.is_running is False

    def test_cannot_restart_after_close(self) -> None:
        p = RetailIntelligencePlatform(_immediate_memory_config()).start()
        p.close()
        with pytest.raises(PlatformLifecycleError):
            p.start()

    def test_accessors_before_start_raise(self) -> None:
        p = RetailIntelligencePlatform(_immediate_memory_config())
        with pytest.raises(PlatformLifecycleError):
            _ = p.repository
        with pytest.raises(PlatformLifecycleError):
            p.analyze()

    def test_failed_startup_leaves_no_running_platform(self) -> None:
        # An unreachable SQLite path fails the storage startup validation; the
        # composition root must roll back cleanly rather than stay half-started.
        config = PlatformConfig(
            storage=StorageConfig.sqlite("/nonexistent-dir/nope.db")
        )
        p = RetailIntelligencePlatform(config)
        with pytest.raises(Exception):
            p.start()
        assert p.is_running is False


# ──────────────────────────────────────────────────────────────
# Configuration-driven enable / disable
# ──────────────────────────────────────────────────────────────
class TestToggles:
    def test_storage_only_platform(self) -> None:
        config = _immediate_memory_config(
            storage=True,
            analytics=False,
            realtime=False,
            dashboard=False,
            business=False,
            recommendation=False,
        )
        with RetailIntelligencePlatform(config).start() as p:
            p.event_bus.publish(_entry(1))
            assert p.repository.count(EventQuery()) == 1

            # Disabled subsystems are inaccessible and analyze() is all-None.
            with pytest.raises(PlatformLifecycleError):
                _ = p.dashboard
            result = p.analyze()
            assert result.snapshot is None
            assert result.evaluation is None
            assert result.report is None

    def test_partial_pipeline_without_dashboard(self) -> None:
        config = _immediate_memory_config(
            dashboard=False,
            realtime=False,
        )
        with RetailIntelligencePlatform(config).start() as p:
            _feed_congested_store(p)
            result = p.analyze()
            assert result.snapshot is None
            assert result.evaluation is not None
            assert result.report is not None

    def test_analytics_without_storage_is_rejected(self) -> None:
        with pytest.raises(PlatformConfigurationError):
            PlatformConfig(
                toggles=SubsystemToggles(storage=False, analytics=True)
            )

    def test_dashboard_without_analytics_is_rejected(self) -> None:
        with pytest.raises(PlatformConfigurationError):
            PlatformConfig(
                toggles=SubsystemToggles(analytics=False, dashboard=True)
            )

    def test_recommendation_without_business_is_rejected(self) -> None:
        with pytest.raises(PlatformConfigurationError):
            PlatformConfig(
                toggles=SubsystemToggles(business=False, recommendation=True)
            )


# ──────────────────────────────────────────────────────────────
# Realtime analytics attached to the bus
# ──────────────────────────────────────────────────────────────
class TestRealtime:
    def test_realtime_reader_reflects_live_events(self) -> None:
        config = _immediate_memory_config(realtime=True)
        with RetailIntelligencePlatform(config).start() as p:
            assert p.realtime.is_running is True
            for i in range(1, 6):
                p.event_bus.publish(_entry(i))
            snapshot = p.realtime.snapshot()
            assert snapshot.processed_events == 5
            assert snapshot.visitor_count == 5


# ──────────────────────────────────────────────────────────────
# build_platform convenience
# ──────────────────────────────────────────────────────────────
class TestBuildPlatform:
    def test_build_platform_starts_when_requested(self) -> None:
        p = build_platform(_immediate_memory_config(), start=True)
        try:
            assert p.is_running is True
        finally:
            p.close()

    def test_build_platform_defers_start(self) -> None:
        p = build_platform(_immediate_memory_config())
        assert p.is_running is False
