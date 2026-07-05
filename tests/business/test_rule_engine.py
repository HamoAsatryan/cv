"""
tests/business/test_rule_engine.py
-----------------------------------
Unit tests for :class:`BusinessRuleEngine` using fake analytics readers.

These exercise the engine's orchestration in isolation from real analytics /
storage: deterministic execution order, per-rule enable / disable, the
``rule_ids`` filter, gathering only the analytics the enabled rules need,
skipping rules whose analytics are unavailable, graceful vs strict handling of
analytics failures, configuration / wiring validation, and thread safety.
"""

from __future__ import annotations

import threading

import pytest

from analytics import (
    AnalyticsWindow,
    ConversionAnalytics,
    ConversionReport,
    DwellTimeAnalytics,
    DwellTimeReport,
    RealtimeAnalytics,
    RealtimeSnapshot,
    ZoneAnalytics,
    ZoneReport,
)
from analytics.ports.errors import DataAccessError
from business import (
    AnalyticsRequirement,
    BusinessRuleEngine,
    Comparison,
    Metric,
    Rule,
    RuleCategory,
    RuleConfigurationError,
    RuleEvaluationError,
    RuleMetadata,
    Severity,
    ThresholdAlertConfig,
)
from business.ports.context import RuleContext
from business.ports.models import RuleResult
from business.rules import (
    LowConversionRule,
    SuspiciousActivityRule,
    ThresholdAlertRule,
    ZoneOverloadRule,
)


class _ExplodingRule(Rule):
    """A rule that always raises — stands in for a buggy plugin rule."""

    def __init__(self, rule_id: str = "exploding") -> None:
        self._metadata = RuleMetadata(
            rule_id=rule_id,
            name="Exploding rule",
            category=RuleCategory.CUSTOM,
            default_severity=Severity.HIGH,
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset()

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        raise RuntimeError("boom: internal rule failure")


class FakeConversion(ConversionAnalytics):
    def __init__(self, report: ConversionReport | None = None, *, error: bool = False):
        self._report = report
        self._error = error
        self.calls = 0

    def conversion_rate(self, window: AnalyticsWindow | None = None) -> ConversionReport:
        self.calls += 1
        if self._error:
            raise DataAccessError("conversion boom")
        w = window if window is not None else AnalyticsWindow()
        return self._report or ConversionReport(
            window=w, visitors=0, purchases=0, exits=0, conversion_rate=0.0
        )


class FakeDwell(DwellTimeAnalytics):
    def __init__(self, report: DwellTimeReport | None = None):
        self._report = report
        self.calls = 0

    def dwell_time(self, window=None, *, event_types=None, percentiles=None):
        self.calls += 1
        w = window if window is not None else AnalyticsWindow()
        return self._report or DwellTimeReport(
            window=w,
            considered_events=0,
            sample_count=0,
            total_seconds=0.0,
            average_seconds=0.0,
            median_seconds=0.0,
            minimum_seconds=0.0,
            maximum_seconds=0.0,
            percentiles=(),
            per_source=(),
        )


class FakeZone(ZoneAnalytics):
    def __init__(self, report: ZoneReport | None = None):
        self._report = report
        self.calls = 0

    def zone_report(self, window=None, *, event_types=None):
        self.calls += 1
        w = window if window is not None else AnalyticsWindow()
        return self._report or ZoneReport(
            window=w, considered_events=0, zoned_events=0, zones=()
        )


class FakeRealtime(RealtimeAnalytics):
    def __init__(self, snapshot: RealtimeSnapshot):
        self._snapshot = snapshot
        self.calls = 0

    def start(self) -> "FakeRealtime":
        return self

    def close(self) -> None:
        return None

    @property
    def is_running(self) -> bool:
        return True

    def snapshot(self, window: AnalyticsWindow | None = None) -> RealtimeSnapshot:
        self.calls += 1
        return self._snapshot

    def reset(self) -> None:
        return None

    def bootstrap(self, window: AnalyticsWindow | None = None) -> int:
        return 0


def _engine(*rules, conversion=None, dwell=None, zone=None, realtime=None, **kw):
    return BusinessRuleEngine(
        list(rules),
        conversion=conversion or FakeConversion(),
        dwell_time=dwell or FakeDwell(),
        zone=zone or FakeZone(),
        realtime=realtime,
        **kw,
    )


class TestOrchestration:
    def test_deterministic_execution_order(self):
        engine = _engine(
            ZoneOverloadRule(), SuspiciousActivityRule(), LowConversionRule()
        )
        evaluation = engine.evaluate()
        assert evaluation.executed_rule_ids == (
            "zone_overload",
            "suspicious_activity",
            "low_conversion",
        )

    def test_gathers_only_needed_reports(self):
        conv = FakeConversion()
        dwell = FakeDwell()
        zone = FakeZone()
        engine = _engine(
            ZoneOverloadRule(), conversion=conv, dwell=dwell, zone=zone
        )
        engine.evaluate()
        assert zone.calls == 1
        # No conversion/dwell rule enabled → those readers are never touched.
        assert conv.calls == 0
        assert dwell.calls == 0

    def test_findings_produced(self, make_conversion):
        conv = FakeConversion(make_conversion(10, 10))
        engine = _engine(SuspiciousActivityRule(), conversion=conv)
        evaluation = engine.evaluate()
        assert evaluation.is_triggered
        assert evaluation.worst_severity is Severity.CRITICAL

    def test_evaluated_at_from_clock(self):
        from datetime import datetime, timezone

        stamp = datetime(2030, 5, 5, tzinfo=timezone.utc)
        engine = _engine(SuspiciousActivityRule(), clock=lambda: stamp)
        assert engine.evaluate().evaluated_at == stamp

    def test_naive_clock_rejected(self):
        from datetime import datetime

        engine = _engine(
            SuspiciousActivityRule(), clock=lambda: datetime(2030, 1, 1)
        )
        with pytest.raises(RuleConfigurationError):
            engine.evaluate()


class TestEnableDisable:
    def test_disable_excludes_rule(self):
        engine = _engine(SuspiciousActivityRule(), LowConversionRule())
        engine.disable("low_conversion")
        assert engine.is_enabled("low_conversion") is False
        evaluation = engine.evaluate()
        assert "low_conversion" not in evaluation.executed_rule_ids
        assert "suspicious_activity" in evaluation.executed_rule_ids

    def test_enable_reincludes_rule(self):
        engine = _engine(SuspiciousActivityRule())
        engine.disable("suspicious_activity")
        engine.enable("suspicious_activity")
        assert engine.is_enabled("suspicious_activity")
        assert engine.evaluate().executed_rule_ids == ("suspicious_activity",)

    def test_enable_disable_idempotent(self):
        engine = _engine(SuspiciousActivityRule())
        engine.enable("suspicious_activity")
        engine.enable("suspicious_activity")
        engine.disable("suspicious_activity")
        engine.disable("suspicious_activity")
        assert engine.is_enabled("suspicious_activity") is False

    def test_unknown_rule_rejected(self):
        engine = _engine(SuspiciousActivityRule())
        for op in (engine.enable, engine.disable, engine.is_enabled):
            with pytest.raises(RuleConfigurationError):
                op("nope")

    def test_disabled_by_config(self):
        from business import SuspiciousActivityConfig

        rule = SuspiciousActivityRule(SuspiciousActivityConfig(enabled=False))
        engine = _engine(rule)
        assert engine.is_enabled("suspicious_activity") is False
        assert engine.evaluate().executed_rule_ids == ()

    def test_rule_ids_filter(self):
        engine = _engine(SuspiciousActivityRule(), LowConversionRule())
        evaluation = engine.evaluate(rule_ids=["low_conversion"])
        assert evaluation.executed_rule_ids == ("low_conversion",)

    def test_rule_ids_filter_unknown_rejected(self):
        engine = _engine(SuspiciousActivityRule())
        with pytest.raises(RuleConfigurationError):
            engine.evaluate(rule_ids=["ghost"])


class TestRequirementsSkipping:
    def test_realtime_rule_skipped_when_not_wired(self):
        alert = ThresholdAlertRule(
            ThresholdAlertConfig(
                alert_id="eps",
                metric=Metric.EVENTS_PER_SECOND,
                comparison=Comparison.GT,
                threshold=1.0,
            )
        )
        engine = _engine(alert)  # no realtime collaborator
        evaluation = engine.evaluate()
        assert evaluation.skipped_rule_ids == ("threshold_alert:eps",)
        assert evaluation.executed_rule_ids == ()

    def test_realtime_rule_runs_when_wired(self, make_realtime):
        alert = ThresholdAlertRule(
            ThresholdAlertConfig(
                alert_id="eps",
                metric=Metric.EVENTS_PER_SECOND,
                comparison=Comparison.GT,
                threshold=1.0,
            )
        )
        engine = _engine(alert, realtime=FakeRealtime(make_realtime(events_per_second=9.0)))
        evaluation = engine.evaluate()
        assert evaluation.executed_rule_ids == ("threshold_alert:eps",)
        assert evaluation.is_triggered


class TestFailureHandling:
    def test_tolerates_partial_failure(self, make_conversion):
        # Conversion reader fails; a zone rule still runs, a conversion rule is
        # skipped, and no error surfaces.
        conv = FakeConversion(error=True)
        engine = _engine(
            SuspiciousActivityRule(),
            ZoneOverloadRule(),
            conversion=conv,
            tolerate_partial_failures=True,
        )
        evaluation = engine.evaluate()
        assert "suspicious_activity" in evaluation.skipped_rule_ids
        assert "zone_overload" in evaluation.executed_rule_ids

    def test_raises_when_not_tolerant(self):
        conv = FakeConversion(error=True)
        engine = _engine(
            SuspiciousActivityRule(),
            conversion=conv,
            tolerate_partial_failures=False,
        )
        with pytest.raises(RuleEvaluationError):
            engine.evaluate()

    def test_failing_rule_is_isolated_and_returns_partial(self, make_conversion):
        # A buggy rule raises, but must not abort the pass: the other rules still
        # run, produce findings, and the failure is reported (not hidden).
        conv = FakeConversion(make_conversion(10, 10))
        engine = _engine(
            _ExplodingRule(),
            SuspiciousActivityRule(),
            conversion=conv,
        )
        evaluation = engine.evaluate()
        assert evaluation.failed_rule_ids == ("exploding",)
        assert "suspicious_activity" in evaluation.executed_rule_ids
        assert "exploding" not in evaluation.executed_rule_ids
        # Partial results survive the failure.
        assert evaluation.is_triggered
        assert evaluation.worst_severity is Severity.CRITICAL

    def test_failing_rule_does_not_appear_in_skipped(self):
        engine = _engine(_ExplodingRule())
        evaluation = engine.evaluate()
        assert evaluation.failed_rule_ids == ("exploding",)
        assert evaluation.skipped_rule_ids == ()
        assert evaluation.executed_rule_ids == ()

    def test_failing_rule_raises_in_strict_mode(self):
        engine = _engine(_ExplodingRule(), tolerate_partial_failures=False)
        with pytest.raises(RuleEvaluationError) as exc_info:
            engine.evaluate()
        # The original rule exception is preserved as the cause.
        assert isinstance(exc_info.value.__cause__, RuntimeError)

    def test_one_failing_rule_never_blocks_the_rest(self, make_conversion):
        # Two healthy rules bracket a failing one; both healthy rules must run.
        conv = FakeConversion(make_conversion(10, 10))
        engine = _engine(
            SuspiciousActivityRule(),
            _ExplodingRule(),
            LowConversionRule(),
            conversion=conv,
        )
        evaluation = engine.evaluate()
        assert evaluation.failed_rule_ids == ("exploding",)
        assert "suspicious_activity" in evaluation.executed_rule_ids
        assert "low_conversion" in evaluation.executed_rule_ids


class TestWiringValidation:
    def test_duplicate_rule_id_rejected(self):
        with pytest.raises(RuleConfigurationError):
            _engine(SuspiciousActivityRule(), SuspiciousActivityRule())

    def test_missing_collaborator_rejected(self):
        with pytest.raises(RuleConfigurationError):
            BusinessRuleEngine(
                [SuspiciousActivityRule()],
                conversion=None,  # type: ignore[arg-type]
                dwell_time=FakeDwell(),
                zone=FakeZone(),
            )

    def test_wrong_collaborator_type_rejected(self):
        with pytest.raises(RuleConfigurationError):
            BusinessRuleEngine(
                [SuspiciousActivityRule()],
                conversion=FakeDwell(),  # type: ignore[arg-type]
                dwell_time=FakeDwell(),
                zone=FakeZone(),
            )

    def test_non_rule_rejected(self):
        with pytest.raises(RuleConfigurationError):
            _engine("not a rule")  # type: ignore[arg-type]

    def test_wrong_realtime_type_rejected(self):
        with pytest.raises(RuleConfigurationError):
            _engine(SuspiciousActivityRule(), realtime=FakeDwell())  # type: ignore[arg-type]


class TestThreadSafety:
    def test_concurrent_evaluate_and_toggle(self, make_conversion):
        conv = FakeConversion(make_conversion(10, 10))
        engine = _engine(
            SuspiciousActivityRule(), LowConversionRule(), conversion=conv
        )
        errors: list[BaseException] = []

        def evaluate_loop() -> None:
            try:
                for _ in range(200):
                    engine.evaluate()
            except BaseException as exc:  # noqa: BLE001 - surface to assertion
                errors.append(exc)

        def toggle_loop() -> None:
            try:
                for _ in range(200):
                    engine.disable("low_conversion")
                    engine.enable("low_conversion")
            except BaseException as exc:  # noqa: BLE001 - surface to assertion
                errors.append(exc)

        threads = [
            threading.Thread(target=evaluate_loop),
            threading.Thread(target=evaluate_loop),
            threading.Thread(target=toggle_loop),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert errors == []
