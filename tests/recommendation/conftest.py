"""
Shared builders for the Recommendation Engine tests.

These fixtures construct valid Business Logic value objects (``RuleResult``,
``RuleEvaluation``) and the ``RecommendationContext`` that wraps them, so
providers and the engine can be unit-tested in isolation — with a hand-built
context — without any analytics, storage, or business-engine wiring. Rule ids
are imported from the (frozen) Business Logic rules so the tests stay in sync
with the real rule identities.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timezone
from typing import Optional

import pytest

from analytics import AnalyticsWindow
from business import RuleCategory, RuleEvaluation, RuleResult, Severity

from recommendation import RecommendationContext

WINDOW = AnalyticsWindow()
EVAL_AT = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
GEN_AT = datetime(2026, 1, 1, 12, 0, 5, tzinfo=timezone.utc)


ResultBuilder = Callable[..., RuleResult]
EvaluationBuilder = Callable[..., RuleEvaluation]
ContextBuilder = Callable[..., RecommendationContext]


@pytest.fixture
def make_result() -> ResultBuilder:
    def _make(
        rule_id: str,
        *,
        severity: Severity = Severity.MEDIUM,
        category: RuleCategory = RuleCategory.OPERATIONS,
        subject: Optional[str] = None,
        message: str = "finding",
        metrics: Iterable[tuple[str, float]] = (),
        rule_name: Optional[str] = None,
    ) -> RuleResult:
        return RuleResult(
            rule_id=rule_id,
            rule_name=rule_name if rule_name is not None else rule_id,
            category=category,
            severity=severity,
            message=message,
            created_at=EVAL_AT,
            window=WINDOW,
            subject=subject,
            metrics=tuple(metrics),
        )

    return _make


@pytest.fixture
def make_evaluation() -> EvaluationBuilder:
    def _make(
        results: Sequence[RuleResult] = (),
        *,
        window: AnalyticsWindow = WINDOW,
        evaluated_at: datetime = EVAL_AT,
        executed_rule_ids: Optional[Sequence[str]] = None,
        skipped_rule_ids: Sequence[str] = (),
    ) -> RuleEvaluation:
        if executed_rule_ids is None:
            seen: list[str] = []
            for result in results:
                if result.rule_id not in seen:
                    seen.append(result.rule_id)
            executed_rule_ids = tuple(seen)
        return RuleEvaluation(
            window=window,
            evaluated_at=evaluated_at,
            results=tuple(results),
            executed_rule_ids=tuple(executed_rule_ids),
            skipped_rule_ids=tuple(skipped_rule_ids),
        )

    return _make


@pytest.fixture
def make_context(make_evaluation: EvaluationBuilder) -> ContextBuilder:
    def _make(
        results: Sequence[RuleResult] = (),
        *,
        snapshot: object = None,
        generated_at: datetime = GEN_AT,
    ) -> RecommendationContext:
        evaluation = make_evaluation(results)
        return RecommendationContext(
            evaluation=evaluation,
            generated_at=generated_at,
            snapshot=snapshot,  # type: ignore[arg-type]
        )

    return _make
