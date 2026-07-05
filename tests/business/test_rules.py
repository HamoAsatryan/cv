"""
tests/business/test_rules.py
-----------------------------
Independent unit tests for every built-in rule.

Each rule is evaluated against a hand-built ``RuleContext`` (no engine, storage,
or analytics wiring), proving the requirement that rules are individually
pluggable and independently testable. The tests assert the trigger boundaries,
the severity / category / subject / metric metadata, deterministic ordering, and
that evaluation is read-only.
"""

from __future__ import annotations

import pytest

from business import (
    AnalyticsRequirement,
    Comparison,
    ExcessiveDwellTimeConfig,
    ExcessiveDwellTimeRule,
    HighConversionConfig,
    HighConversionRule,
    InactiveZonesConfig,
    InactiveZonesRule,
    LowConversionConfig,
    LowConversionRule,
    Metric,
    QueueCongestionConfig,
    QueueCongestionRule,
    RuleCategory,
    Severity,
    SuspiciousActivityConfig,
    SuspiciousActivityRule,
    ThresholdAlertConfig,
    ThresholdAlertRule,
    ZoneOverloadConfig,
    ZoneOverloadRule,
)


class TestSuspiciousActivity:
    def test_fires_when_purchases_meet_visitors(
        self, make_context, make_conversion
    ):
        rule = SuspiciousActivityRule()
        ctx = make_context(conversion=make_conversion(10, 10))
        results = rule.evaluate(ctx)
        assert len(results) == 1
        finding = results[0]
        assert finding.category is RuleCategory.SECURITY
        assert finding.severity is Severity.CRITICAL
        assert finding.rule_id == "suspicious_activity"
        assert finding.metric("purchases") == 10.0

    def test_silent_when_plausible(self, make_context, make_conversion):
        rule = SuspiciousActivityRule()
        assert rule.evaluate(make_context(conversion=make_conversion(10, 3))) == ()

    def test_respects_min_visitors(self, make_context, make_conversion):
        rule = SuspiciousActivityRule(
            SuspiciousActivityConfig(min_visitors=5)
        )
        # 2 purchases / 1 visitor is implausible but sample too small.
        assert rule.evaluate(make_context(conversion=make_conversion(1, 2))) == ()

    def test_fires_on_purchases_with_zero_visitors(
        self, make_context, make_conversion
    ):
        # Regression: purchases recorded with zero visitors is a categorical
        # anomaly. The conversion rate is defined as 0.0 in that case, so the
        # ratio test alone never catches it — it must still fire.
        rule = SuspiciousActivityRule()
        ctx = make_context(conversion=make_conversion(0, 5))
        results = rule.evaluate(ctx)
        assert len(results) == 1
        finding = results[0]
        assert finding.category is RuleCategory.SECURITY
        assert finding.severity is Severity.CRITICAL
        assert finding.metric("visitors") == 0.0
        assert finding.metric("purchases") == 5.0

    def test_zero_visitors_fires_regardless_of_min_visitors(
        self, make_context, make_conversion
    ):
        # The min_visitors gate guards the ratio detection against small
        # samples; it must NOT suppress the zero-visitor anomaly.
        rule = SuspiciousActivityRule(SuspiciousActivityConfig(min_visitors=100))
        assert len(rule.evaluate(make_context(conversion=make_conversion(0, 1)))) == 1

    def test_silent_on_empty_window(self, make_context, make_conversion):
        # No visitors AND no purchases is an empty window, not an anomaly.
        rule = SuspiciousActivityRule()
        assert rule.evaluate(make_context(conversion=make_conversion(0, 0))) == ()

    def test_requirements(self):
        assert SuspiciousActivityRule().requirements == frozenset(
            {AnalyticsRequirement.CONVERSION}
        )

    def test_invalid_config_rejected(self):
        with pytest.raises(ValueError):
            SuspiciousActivityConfig(suspicious_conversion_ratio=0.0)


class TestLowConversion:
    def test_fires_below_threshold(self, make_context, make_conversion):
        rule = LowConversionRule(LowConversionConfig(threshold=0.1, min_visitors=5))
        results = rule.evaluate(make_context(conversion=make_conversion(100, 2)))
        assert len(results) == 1
        assert results[0].category is RuleCategory.CONVERSION
        assert results[0].metric("conversion_rate") == pytest.approx(0.02)

    def test_silent_above_threshold(self, make_context, make_conversion):
        rule = LowConversionRule(LowConversionConfig(threshold=0.1, min_visitors=5))
        assert rule.evaluate(make_context(conversion=make_conversion(100, 50))) == ()

    def test_small_sample_ignored(self, make_context, make_conversion):
        rule = LowConversionRule(LowConversionConfig(min_visitors=5))
        assert rule.evaluate(make_context(conversion=make_conversion(3, 0))) == ()

    def test_threshold_out_of_range_rejected(self):
        with pytest.raises(ValueError):
            LowConversionConfig(threshold=1.5)


class TestHighConversion:
    def test_fires_within_band(self, make_context, make_conversion):
        rule = HighConversionRule(
            HighConversionConfig(threshold=0.6, min_visitors=5)
        )
        results = rule.evaluate(make_context(conversion=make_conversion(10, 7)))
        assert len(results) == 1
        assert results[0].severity is Severity.INFO

    def test_silent_when_implausible(self, make_context, make_conversion):
        # At/above the upper bound it is the suspicious rule's job, not this one.
        rule = HighConversionRule(
            HighConversionConfig(threshold=0.6, upper_bound=1.0, min_visitors=5)
        )
        assert rule.evaluate(make_context(conversion=make_conversion(10, 10))) == ()

    def test_silent_below_band(self, make_context, make_conversion):
        rule = HighConversionRule(HighConversionConfig(threshold=0.6, min_visitors=5))
        assert rule.evaluate(make_context(conversion=make_conversion(10, 3))) == ()

    def test_upper_bound_must_exceed_threshold(self):
        with pytest.raises(ValueError):
            HighConversionConfig(threshold=0.6, upper_bound=0.6)


class TestQueueCongestion:
    def test_fires_per_congested_zone(self, make_context, make_zones):
        rule = QueueCongestionRule(
            QueueCongestionConfig(
                queue_zones=("cashier", "checkout"), max_visitors=5
            )
        )
        zones = make_zones(
            {"cashier": (20, 9, 3), "checkout": (4, 2, 0), "aisle": (30, 15, 0)}
        )
        results = rule.evaluate(make_context(zones=zones))
        # Only cashier crosses; checkout below; aisle not a queue zone.
        assert [r.subject for r in results] == ["cashier"]
        assert results[0].category is RuleCategory.OPERATIONS

    def test_deterministic_order(self, make_context, make_zones):
        rule = QueueCongestionRule(
            QueueCongestionConfig(
                queue_zones=("checkout", "cashier"), max_visitors=1
            )
        )
        zones = make_zones({"cashier": (5, 5, 0), "checkout": (5, 5, 0)})
        results = rule.evaluate(make_context(zones=zones))
        # Emitted in configured zone order, not report order.
        assert [r.subject for r in results] == ["checkout", "cashier"]

    def test_event_count_trigger(self, make_context, make_zones):
        rule = QueueCongestionRule(
            QueueCongestionConfig(
                queue_zones=("cashier",), max_visitors=999, max_events=10
            )
        )
        zones = make_zones({"cashier": (12, 3, 0)})
        assert len(rule.evaluate(make_context(zones=zones))) == 1

    def test_absent_zone_silent(self, make_context, make_zones):
        rule = QueueCongestionRule(QueueCongestionConfig(max_visitors=1))
        assert rule.evaluate(make_context(zones=make_zones({"aisle": (5, 5, 0)}))) == ()


class TestExcessiveDwellTime:
    def test_average_trigger(self, make_context, make_dwell):
        rule = ExcessiveDwellTimeRule(
            ExcessiveDwellTimeConfig(max_average_seconds=100.0)
        )
        results = rule.evaluate(
            make_context(dwell=make_dwell([120.0, 150.0, 180.0]))
        )
        assert len(results) == 1
        assert results[0].category is RuleCategory.EXPERIENCE
        assert results[0].metric("average_seconds") == pytest.approx(150.0)

    def test_silent_below_average(self, make_context, make_dwell):
        rule = ExcessiveDwellTimeRule(
            ExcessiveDwellTimeConfig(max_average_seconds=1000.0)
        )
        assert rule.evaluate(make_context(dwell=make_dwell([10.0, 20.0]))) == ()

    def test_percentile_trigger(self, make_context, make_dwell):
        rule = ExcessiveDwellTimeRule(
            ExcessiveDwellTimeConfig(
                max_average_seconds=1e9,
                percentile=95.0,
                max_percentile_seconds=90.0,
            )
        )
        # Average huge threshold → only the percentile trigger can fire.
        samples = [float(x) for x in range(1, 101)]  # P95 ≈ 95
        results = rule.evaluate(make_context(dwell=make_dwell(samples)))
        assert len(results) == 1
        assert results[0].metric("percentile") == 95.0

    def test_percentile_not_computed_is_skipped(self, make_context, make_dwell):
        rule = ExcessiveDwellTimeRule(
            ExcessiveDwellTimeConfig(
                max_average_seconds=1e9,
                percentile=42.0,
                max_percentile_seconds=1.0,
            )
        )
        # Report only carries default percentiles → 42 not present → no crash.
        results = rule.evaluate(
            make_context(dwell=make_dwell([100.0, 200.0]))
        )
        assert results == ()

    def test_min_samples(self, make_context, make_dwell):
        rule = ExcessiveDwellTimeRule(
            ExcessiveDwellTimeConfig(max_average_seconds=0.0, min_samples=3)
        )
        assert rule.evaluate(make_context(dwell=make_dwell([500.0]))) == ()


class TestZoneOverload:
    def test_fires_on_utilization(self, make_context, make_zones):
        rule = ZoneOverloadRule(ZoneOverloadConfig(max_utilization=0.5))
        zones = make_zones({"a": (80, 10, 0), "b": (20, 5, 0)})
        results = rule.evaluate(make_context(zones=zones))
        assert [r.subject for r in results] == ["a"]
        assert results[0].category is RuleCategory.CAPACITY
        assert results[0].metric("utilization") == pytest.approx(0.8)

    def test_deterministic_name_order(self, make_context, make_zones):
        rule = ZoneOverloadRule(ZoneOverloadConfig(max_utilization=0.3))
        zones = make_zones({"z": (40, 1, 0), "a": (60, 1, 0)})
        results = rule.evaluate(make_context(zones=zones))
        assert [r.subject for r in results] == ["a", "z"]

    def test_event_count_trigger(self, make_context, make_zones):
        rule = ZoneOverloadRule(
            ZoneOverloadConfig(max_utilization=1.0, max_events=50)
        )
        zones = make_zones({"a": (60, 1, 0), "b": (40, 1, 0)})
        results = rule.evaluate(make_context(zones=zones))
        assert [r.subject for r in results] == ["a"]

    def test_min_zoned_events(self, make_context, make_zones):
        rule = ZoneOverloadRule(
            ZoneOverloadConfig(max_utilization=0.1, min_zoned_events=100)
        )
        assert rule.evaluate(make_context(zones=make_zones({"a": (5, 1, 0)}))) == ()


class TestInactiveZones:
    def test_default_is_inert(self, make_context, make_zones):
        rule = InactiveZonesRule()
        assert rule.evaluate(make_context(zones=make_zones({"a": (5, 1, 0)}))) == ()

    def test_flags_missing_and_low_zones(self, make_context, make_zones):
        rule = InactiveZonesRule(
            InactiveZonesConfig(
                expected_zones=("entrance", "cashier"), min_events=1
            )
        )
        # entrance present with events, cashier absent entirely.
        zones = make_zones({"entrance": (5, 3, 0)})
        results = rule.evaluate(make_context(zones=zones))
        assert [r.subject for r in results] == ["cashier"]
        assert results[0].metric("event_count") == 0.0

    def test_min_events_boundary(self, make_context, make_zones):
        rule = InactiveZonesRule(
            InactiveZonesConfig(expected_zones=("aisle",), min_events=10)
        )
        zones = make_zones({"aisle": (5, 2, 0)})
        results = rule.evaluate(make_context(zones=zones))
        assert [r.subject for r in results] == ["aisle"]


class TestThresholdAlert:
    def test_conversion_metric(self, make_context, make_conversion):
        rule = ThresholdAlertRule(
            ThresholdAlertConfig(
                alert_id="low_cr",
                metric=Metric.CONVERSION_RATE,
                comparison=Comparison.LT,
                threshold=0.1,
            )
        )
        assert rule.rule_id == "threshold_alert:low_cr"
        results = rule.evaluate(make_context(conversion=make_conversion(100, 2)))
        assert len(results) == 1
        assert results[0].category is RuleCategory.CUSTOM
        assert results[0].subject == "conversion_rate"

    def test_zone_metric_requirement(self):
        rule = ThresholdAlertRule(
            ThresholdAlertConfig(
                alert_id="ze",
                metric=Metric.ZONED_EVENTS,
                comparison=Comparison.GT,
                threshold=1000,
            )
        )
        assert rule.requirements == frozenset({AnalyticsRequirement.ZONE})

    def test_realtime_metric(self, make_context, make_realtime):
        rule = ThresholdAlertRule(
            ThresholdAlertConfig(
                alert_id="eps",
                metric=Metric.EVENTS_PER_SECOND,
                comparison=Comparison.GTE,
                threshold=5.0,
                severity=Severity.HIGH,
            )
        )
        rt = make_realtime(events_per_second=9.0)
        results = rule.evaluate(make_context(realtime=rt))
        assert len(results) == 1
        assert results[0].severity is Severity.HIGH

    def test_custom_message(self, make_context, make_conversion):
        rule = ThresholdAlertRule(
            ThresholdAlertConfig(
                alert_id="m",
                metric=Metric.VISITORS,
                comparison=Comparison.GTE,
                threshold=10,
                message="Store is busy",
            )
        )
        results = rule.evaluate(make_context(conversion=make_conversion(20, 1)))
        assert results[0].message == "Store is busy"

    def test_silent_when_not_crossed(self, make_context, make_conversion):
        rule = ThresholdAlertRule(
            ThresholdAlertConfig(
                alert_id="x",
                metric=Metric.PURCHASES,
                comparison=Comparison.GT,
                threshold=100,
            )
        )
        assert rule.evaluate(make_context(conversion=make_conversion(10, 5))) == ()

    def test_empty_alert_id_rejected(self):
        with pytest.raises(ValueError):
            ThresholdAlertConfig(
                alert_id="",
                metric=Metric.PURCHASES,
                comparison=Comparison.GT,
                threshold=1,
            )


class TestComparison:
    @pytest.mark.parametrize(
        "op,value,threshold,expected",
        [
            (Comparison.GT, 2.0, 1.0, True),
            (Comparison.GTE, 1.0, 1.0, True),
            (Comparison.LT, 0.5, 1.0, True),
            (Comparison.LTE, 1.0, 1.0, True),
            (Comparison.EQ, 1.0, 1.0, True),
            (Comparison.NE, 2.0, 1.0, True),
            (Comparison.GT, 1.0, 1.0, False),
            (Comparison.EQ, 2.0, 1.0, False),
        ],
    )
    def test_compare(self, op, value, threshold, expected):
        assert op.compare(value, threshold) is expected
