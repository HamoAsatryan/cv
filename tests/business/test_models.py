"""
tests/business/test_models.py
------------------------------
Unit tests for the Business Logic value objects: the ``Severity`` /
``RuleCategory`` / ``AnalyticsRequirement`` enums, ``RuleMetadata``,
``RuleResult``, ``RuleEvaluation``, and ``RuleContext``. These prove the DTOs
are immutable, self-validating, and expose the helper behaviour rules and
consumers rely on.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

import pytest

from analytics import AnalyticsWindow
from business import (
    AnalyticsRequirement,
    RuleCategory,
    RuleEvaluation,
    RuleMetadata,
    RuleResult,
    Severity,
    worst_severity,
)
from business import RuleContext, RuleEvaluationError

TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


class TestSeverity:
    def test_ordering(self):
        assert Severity.INFO.level < Severity.CRITICAL.level
        assert Severity.HIGH.is_at_least(Severity.MEDIUM)
        assert Severity.MEDIUM.is_at_least(Severity.MEDIUM)
        assert not Severity.LOW.is_at_least(Severity.HIGH)

    def test_worst_severity(self):
        assert worst_severity() is None
        assert (
            worst_severity(Severity.INFO, Severity.CRITICAL, Severity.LOW)
            is Severity.CRITICAL
        )


class TestRuleMetadata:
    def test_valid(self):
        meta = RuleMetadata(
            rule_id="r1",
            name="Rule one",
            category=RuleCategory.SECURITY,
            default_severity=Severity.HIGH,
        )
        assert meta.enabled is True
        assert meta.tags == ()

    @pytest.mark.parametrize("rule_id", ["", None])
    def test_empty_rule_id_rejected(self, rule_id):
        with pytest.raises((ValueError, TypeError)):
            RuleMetadata(
                rule_id=rule_id,  # type: ignore[arg-type]
                name="n",
                category=RuleCategory.SECURITY,
                default_severity=Severity.HIGH,
            )

    def test_wrong_types_rejected(self):
        with pytest.raises(ValueError):
            RuleMetadata(
                rule_id="r",
                name="n",
                category="security",  # type: ignore[arg-type]
                default_severity=Severity.HIGH,
            )
        with pytest.raises(ValueError):
            RuleMetadata(
                rule_id="r",
                name="n",
                category=RuleCategory.SECURITY,
                default_severity="high",  # type: ignore[arg-type]
            )


class TestRuleResult:
    def _result(self, **overrides) -> RuleResult:
        kwargs = dict(
            rule_id="r1",
            rule_name="Rule one",
            category=RuleCategory.CONVERSION,
            severity=Severity.MEDIUM,
            message="something happened",
            created_at=TS,
            window=AnalyticsWindow(),
            metrics=(("b", 2.0), ("a", 1.0)),
        )
        kwargs.update(overrides)
        return RuleResult(**kwargs)

    def test_metrics_sorted_and_frozen(self):
        result = self._result()
        assert result.metrics == (("a", 1.0), ("b", 2.0))
        assert result.metric("a") == 1.0
        assert result.metric("missing") is None
        assert result.metric_map == {"a": 1.0, "b": 2.0}

    def test_is_immutable(self):
        result = self._result()
        with pytest.raises(FrozenInstanceError):
            result.severity = Severity.CRITICAL  # type: ignore[misc]

    def test_naive_timestamp_rejected(self):
        with pytest.raises(ValueError):
            self._result(created_at=datetime(2026, 1, 1))

    def test_empty_message_rejected(self):
        with pytest.raises(ValueError):
            self._result(message="")

    def test_non_finite_metric_rejected(self):
        with pytest.raises(ValueError):
            self._result(metrics=(("x", float("inf")),))

    def test_hashable(self):
        # Frozen + tuple fields → hashable, so results can go in a set.
        assert len({self._result(), self._result()}) == 1


class TestRuleEvaluation:
    def _result(self, rule_id: str, category: RuleCategory, sev: Severity):
        return RuleResult(
            rule_id=rule_id,
            rule_name=rule_id,
            category=category,
            severity=sev,
            message="m",
            created_at=TS,
            window=AnalyticsWindow(),
        )

    def test_helpers(self):
        r1 = self._result("a", RuleCategory.SECURITY, Severity.CRITICAL)
        r2 = self._result("b", RuleCategory.CONVERSION, Severity.LOW)
        evaluation = RuleEvaluation(
            window=AnalyticsWindow(),
            evaluated_at=TS,
            results=(r1, r2),
            executed_rule_ids=("a", "b"),
        )
        assert evaluation.is_triggered is True
        assert evaluation.worst_severity is Severity.CRITICAL
        assert evaluation.for_rule("a") == (r1,)
        assert evaluation.by_category(RuleCategory.CONVERSION) == (r2,)
        assert evaluation.by_severity(Severity.HIGH) == (r1,)

    def test_empty_evaluation(self):
        evaluation = RuleEvaluation(
            window=AnalyticsWindow(),
            evaluated_at=TS,
            results=(),
            executed_rule_ids=(),
        )
        assert evaluation.is_triggered is False
        assert evaluation.worst_severity is None

    def test_naive_timestamp_rejected(self):
        with pytest.raises(ValueError):
            RuleEvaluation(
                window=AnalyticsWindow(),
                evaluated_at=datetime(2026, 1, 1),
                results=(),
                executed_rule_ids=(),
            )


class TestRuleContext:
    def test_naive_timestamp_rejected(self):
        with pytest.raises(ValueError):
            RuleContext(
                window=AnalyticsWindow(), evaluated_at=datetime(2026, 1, 1)
            )

    def test_require_missing_raises(self, make_context):
        ctx = make_context()
        with pytest.raises(RuleEvaluationError):
            ctx.require_conversion()
        with pytest.raises(RuleEvaluationError):
            ctx.require_dwell()
        with pytest.raises(RuleEvaluationError):
            ctx.require_zones()
        with pytest.raises(RuleEvaluationError):
            ctx.require_realtime()

    def test_availability(self, make_context, make_conversion):
        ctx = make_context(conversion=make_conversion(10, 1))
        assert ctx.has(AnalyticsRequirement.CONVERSION) is True
        assert ctx.has(AnalyticsRequirement.ZONE) is False
        assert ctx.available() == frozenset({AnalyticsRequirement.CONVERSION})
        assert ctx.satisfies(frozenset({AnalyticsRequirement.CONVERSION}))
        assert not ctx.satisfies(
            frozenset(
                {AnalyticsRequirement.CONVERSION, AnalyticsRequirement.ZONE}
            )
        )
        assert ctx.require_conversion().visitors == 10

    def test_report_window_mismatch_rejected(self, make_conversion):
        other = AnalyticsWindow(sources=("cam",))
        with pytest.raises(ValueError):
            RuleContext(
                window=AnalyticsWindow(),
                evaluated_at=TS,
                conversion=make_conversion(10, 1, window=other),
            )
