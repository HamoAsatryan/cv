"""
tests/business/test_integration.py
------------------------------------
Integration tests for the Business Logic Layer against the *real* Analytics
Engine reading a *real* ``SQLiteEventRepository`` (no mocks). Events are
persisted by the Storage System; the Analytics Engine computes its reports over
them purely by reading through the repository; and the rule engine evaluates its
rules over those reports end to end.

These prove the composition-root scenario the architecture intends
(PLATFORM_ARCHITECTURE §1.5): the Business Logic Layer depends only on the
analytics abstractions, computes no analytics itself, never touches SQLite, and
turns real analytics outputs into business findings.

Isolation: in-memory SQLite; deterministic (an injected clock) and CI-friendly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from analytics import AnalyticsEngine, build_conversion_analytics
from event import Event
from event_bus import EventBus
from local_event_bus import LocalEventBus
from storage import EventQuery
from business import (
    Comparison,
    ExcessiveDwellTimeConfig,
    InactiveZonesConfig,
    Metric,
    QueueCongestionConfig,
    RuleCategory,
    RuleEngineConfig,
    Severity,
    ThresholdAlertConfig,
    ZoneOverloadConfig,
    build_rule_engine,
    build_rule_engine_from_analytics,
)

FIXED_CLOCK = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)


def _clock() -> datetime:
    return FIXED_CLOCK


def _event(
    event_type: str,
    *,
    source: str = "cam",
    zone: Any = None,
    track_id: int = 0,
    cashier_seconds: Any = None,
) -> Event:
    # Include the CV payload fields (track_id / frame / time_sec) so that the
    # persisted rows round-trip through the Storage System's concrete-type
    # deserialization (entry/exit/purchase reconstruct as CVEvent subclasses).
    payload: dict[str, Any] = {
        "track_id": track_id,
        "frame": 1,
        "time_sec": 1.0,
    }
    if zone is not None:
        payload["zone"] = zone
    if cashier_seconds is not None:
        payload["cashier_seconds"] = cashier_seconds
    return Event(event_type=event_type, source=source, payload=payload)


def _engine_over(repo, *, config: RuleEngineConfig | None = None):
    analytics = AnalyticsEngine(repo)
    return build_rule_engine_from_analytics(
        analytics, config=config, clock=_clock
    )


class TestSuspiciousActivityEndToEnd:
    def test_more_purchases_than_visitors_fires(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(10)])
        repo.save_many([_event("purchase", track_id=i) for i in range(12)])
        engine = _engine_over(repo)
        evaluation = engine.evaluate()
        suspicious = evaluation.for_rule("suspicious_activity")
        assert len(suspicious) == 1
        assert suspicious[0].severity is Severity.CRITICAL
        assert suspicious[0].category is RuleCategory.SECURITY
        assert evaluation.evaluated_at == FIXED_CLOCK

    def test_healthy_store_no_security_finding(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(100)])
        repo.save_many([_event("purchase", track_id=i) for i in range(20)])
        engine = _engine_over(repo)
        evaluation = engine.evaluate()
        assert evaluation.for_rule("suspicious_activity") == ()


class TestConversionRulesEndToEnd:
    def test_low_conversion_fires(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(100)])
        repo.save_many([_event("purchase", track_id=i) for i in range(2)])
        engine = _engine_over(repo)
        low = engine.evaluate().for_rule("low_conversion")
        assert len(low) == 1
        assert low[0].metric("conversion_rate") == pytest.approx(0.02)

    def test_high_conversion_fires(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(10)])
        repo.save_many([_event("purchase", track_id=i) for i in range(7)])
        engine = _engine_over(repo)
        evaluation = engine.evaluate()
        assert len(evaluation.for_rule("high_conversion")) == 1
        # 0.7 is within [0.6, 1.0) so it is high, not suspicious.
        assert evaluation.for_rule("suspicious_activity") == ()


class TestZoneRulesEndToEnd:
    def test_zone_overload_and_queue_congestion(self, repo):
        # 20 distinct visitors through the cashier zone, a few elsewhere.
        repo.save_many(
            [
                _event("entry", zone="cashier", track_id=i)
                for i in range(20)
            ]
        )
        repo.save_many(
            [_event("entry", zone="aisle", track_id=100 + i) for i in range(2)]
        )
        config = RuleEngineConfig(
            queue_congestion=QueueCongestionConfig(
                queue_zones=("cashier",), max_visitors=5
            ),
            zone_overload=ZoneOverloadConfig(max_utilization=0.5),
        )
        evaluation = _engine_over(repo, config=config).evaluate()
        queue = evaluation.for_rule("queue_congestion")
        overload = evaluation.for_rule("zone_overload")
        assert [f.subject for f in queue] == ["cashier"]
        assert [f.subject for f in overload] == ["cashier"]

    def test_inactive_zones_detected(self, repo):
        repo.save(_event("entry", zone="entrance", track_id=1))
        config = RuleEngineConfig(
            inactive_zones=InactiveZonesConfig(
                expected_zones=("entrance", "electronics")
            )
        )
        evaluation = _engine_over(repo, config=config).evaluate()
        inactive = evaluation.for_rule("inactive_zones")
        # entrance is active; electronics never seen → flagged.
        assert [f.subject for f in inactive] == ["electronics"]


class TestDwellRuleEndToEnd:
    def test_excessive_dwell_fires(self, repo):
        repo.save_many(
            [
                _event("purchase", track_id=i, cashier_seconds=600.0)
                for i in range(5)
            ]
        )
        config = RuleEngineConfig(
            excessive_dwell_time=ExcessiveDwellTimeConfig(
                max_average_seconds=300.0
            )
        )
        evaluation = _engine_over(repo, config=config).evaluate()
        dwell = evaluation.for_rule("excessive_dwell_time")
        assert len(dwell) == 1
        assert dwell[0].metric("average_seconds") == pytest.approx(600.0)


class TestThresholdAlertEndToEnd:
    def test_conversion_threshold_alert(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(50)])
        repo.save_many([_event("purchase", track_id=i) for i in range(1)])
        config = RuleEngineConfig(
            threshold_alerts=(
                ThresholdAlertConfig(
                    alert_id="cr_floor",
                    metric=Metric.CONVERSION_RATE,
                    comparison=Comparison.LT,
                    threshold=0.1,
                    severity=Severity.HIGH,
                ),
            )
        )
        evaluation = _engine_over(repo, config=config).evaluate()
        alert = evaluation.for_rule("threshold_alert:cr_floor")
        assert len(alert) == 1
        assert alert[0].severity is Severity.HIGH


class TestRealtimeEndToEnd:
    def test_realtime_threshold_alert(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(8)])
        analytics = AnalyticsEngine(repo)
        bus: EventBus = LocalEventBus()
        realtime = analytics.realtime(
            bus, event_types=(Event,), start=True
        )
        try:
            realtime.bootstrap()  # warm from the 8 persisted events
            config = RuleEngineConfig(
                threshold_alerts=(
                    ThresholdAlertConfig(
                        alert_id="rt",
                        metric=Metric.PROCESSED_EVENTS,
                        comparison=Comparison.GT,
                        threshold=0,
                    ),
                )
            )
            engine = build_rule_engine_from_analytics(
                analytics, realtime=realtime, config=config, clock=_clock
            )
            evaluation = engine.evaluate()
            assert len(evaluation.for_rule("threshold_alert:rt")) == 1
        finally:
            realtime.close()

    def test_realtime_rule_skipped_without_engine(self, repo):
        config = RuleEngineConfig(
            threshold_alerts=(
                ThresholdAlertConfig(
                    alert_id="rt",
                    metric=Metric.PROCESSED_EVENTS,
                    comparison=Comparison.GT,
                    threshold=0,
                ),
            )
        )
        engine = _engine_over(repo, config=config)
        evaluation = engine.evaluate()
        assert "threshold_alert:rt" in evaluation.skipped_rule_ids


class TestReadOnlyGuarantee:
    def test_evaluation_does_not_mutate_store(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(5)])
        before = repo.count(EventQuery())
        engine = _engine_over(repo)
        engine.evaluate()
        engine.evaluate()
        assert repo.count(EventQuery()) == before

    def test_repeatable_results(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(10)])
        repo.save_many([_event("purchase", track_id=i) for i in range(12)])
        engine = _engine_over(repo)
        first = engine.evaluate()
        second = engine.evaluate()
        assert first.results == second.results
        assert first.executed_rule_ids == second.executed_rule_ids


class TestBuildFromPortsEndToEnd:
    def test_build_rule_engine_from_ports(self, repo):
        repo.save_many([_event("entry", track_id=i) for i in range(10)])
        repo.save_many([_event("purchase", track_id=i) for i in range(11)])
        engine = build_rule_engine(
            conversion=build_conversion_analytics(repo),
            dwell_time=AnalyticsEngine(repo).dwell_time,
            zone=AnalyticsEngine(repo).zone,
            clock=_clock,
        )
        evaluation = engine.evaluate()
        assert evaluation.is_triggered
