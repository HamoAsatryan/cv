"""
tests/business/test_business_factory.py
----------------------------------------
Unit tests for the Business Logic composition helpers: ``build_default_rules``,
``build_rule_engine``, and ``build_rule_engine_from_analytics``. These prove the
default rule set / order, configuration injection, and that the builders return
the ``RuleEngine`` abstraction wired over the analytics abstractions (exercised
over a real, empty in-memory Analytics Engine so no metric is duplicated).

The module basename is deliberately ``test_business_factory`` (not
``test_factory``) so it never collides with ``tests/storage/test_factory.py``
under pytest's default import mode.
"""

from __future__ import annotations

import pytest

from analytics import AnalyticsEngine
from business import (
    RuleConfigurationError,
    RuleEngine,
    RuleEngineConfig,
    build_default_rules,
    build_rule_engine,
    build_rule_engine_from_analytics,
)
from business.rules import LowConversionConfig, ThresholdAlertConfig
from business.rules.threshold_alert import Comparison, Metric

EXPECTED_DEFAULT_ORDER = (
    "suspicious_activity",
    "low_conversion",
    "high_conversion",
    "queue_congestion",
    "excessive_dwell_time",
    "zone_overload",
    "inactive_zones",
)


class TestBuildDefaultRules:
    def test_default_order(self):
        rules = build_default_rules()
        assert tuple(r.metadata.rule_id for r in rules) == EXPECTED_DEFAULT_ORDER

    def test_threshold_alerts_appended(self):
        config = RuleEngineConfig(
            threshold_alerts=(
                ThresholdAlertConfig(
                    alert_id="a",
                    metric=Metric.VISITORS,
                    comparison=Comparison.GT,
                    threshold=1,
                ),
                ThresholdAlertConfig(
                    alert_id="b",
                    metric=Metric.PURCHASES,
                    comparison=Comparison.GT,
                    threshold=1,
                ),
            )
        )
        ids = [r.metadata.rule_id for r in build_default_rules(config)]
        assert ids[-2:] == ["threshold_alert:a", "threshold_alert:b"]

    def test_config_injection(self):
        config = RuleEngineConfig(
            low_conversion=LowConversionConfig(threshold=0.2)
        )
        rules = {r.metadata.rule_id: r for r in build_default_rules(config)}
        assert rules["low_conversion"].config.threshold == 0.2  # type: ignore[attr-defined]

    def test_duplicate_alert_id_rejected(self):
        with pytest.raises(ValueError):
            RuleEngineConfig(
                threshold_alerts=(
                    ThresholdAlertConfig(
                        alert_id="dup",
                        metric=Metric.VISITORS,
                        comparison=Comparison.GT,
                        threshold=1,
                    ),
                    ThresholdAlertConfig(
                        alert_id="dup",
                        metric=Metric.PURCHASES,
                        comparison=Comparison.GT,
                        threshold=1,
                    ),
                )
            )


class TestBuildRuleEngine:
    def test_from_ports_returns_abstraction(self, repo):
        engine = AnalyticsEngine(repo)
        rule_engine = build_rule_engine(
            conversion=engine.conversion,
            dwell_time=engine.dwell_time,
            zone=engine.zone,
        )
        assert isinstance(rule_engine, RuleEngine)
        assert rule_engine.rule_metadata()[0].rule_id == "suspicious_activity"

    def test_from_analytics_returns_abstraction(self, repo):
        engine = AnalyticsEngine(repo)
        rule_engine = build_rule_engine_from_analytics(engine)
        assert isinstance(rule_engine, RuleEngine)
        # Empty store → an evaluation runs cleanly with no findings.
        evaluation = rule_engine.evaluate()
        assert evaluation.is_triggered is False
        assert set(evaluation.executed_rule_ids) == set(EXPECTED_DEFAULT_ORDER)

    def test_from_analytics_rejects_non_engine(self):
        with pytest.raises(RuleConfigurationError):
            build_rule_engine_from_analytics(object())  # type: ignore[arg-type]
