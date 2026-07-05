"""
api/schemas/business.py
-----------------------
Response schemas for the Business rule-evaluation endpoint.

Mirrors :class:`~business.RuleEvaluation` and :class:`~business.RuleResult`.
Severity and category are projected onto the string values of the business
enums; numeric evidence is exposed as a plain ``{name: value}`` map.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from business import RuleCategory, RuleEvaluation, RuleResult, Severity

from api.schemas.common import AnalyticsWindowSchema


class RuleResultSchema(BaseModel):
    """Wire representation of a :class:`~business.RuleResult`."""

    model_config = ConfigDict(frozen=True)

    rule_id: str
    rule_name: str
    category: RuleCategory
    severity: Severity
    message: str
    created_at: datetime
    window: AnalyticsWindowSchema
    subject: str | None
    metrics: dict[str, float] = Field(
        description="Numeric evidence backing the finding."
    )
    tags: list[str]

    @classmethod
    def from_domain(cls, result: RuleResult) -> "RuleResultSchema":
        return cls(
            rule_id=result.rule_id,
            rule_name=result.rule_name,
            category=result.category,
            severity=result.severity,
            message=result.message,
            created_at=result.created_at,
            window=AnalyticsWindowSchema.from_domain(result.window),
            subject=result.subject,
            metrics=result.metric_map,
            tags=list(result.tags),
        )


class RuleEvaluationSchema(BaseModel):
    """Wire representation of a :class:`~business.RuleEvaluation`."""

    model_config = ConfigDict(frozen=True)

    window: AnalyticsWindowSchema
    evaluated_at: datetime
    is_triggered: bool
    worst_severity: Severity | None
    results: list[RuleResultSchema]
    executed_rule_ids: list[str]
    skipped_rule_ids: list[str]
    failed_rule_ids: list[str] = Field(
        default_factory=list,
        description="Rule ids isolated after raising during evaluation.",
    )

    @classmethod
    def from_domain(cls, evaluation: RuleEvaluation) -> "RuleEvaluationSchema":
        return cls(
            window=AnalyticsWindowSchema.from_domain(evaluation.window),
            evaluated_at=evaluation.evaluated_at,
            is_triggered=evaluation.is_triggered,
            worst_severity=evaluation.worst_severity,
            results=[RuleResultSchema.from_domain(r) for r in evaluation.results],
            executed_rule_ids=list(evaluation.executed_rule_ids),
            skipped_rule_ids=list(evaluation.skipped_rule_ids),
            failed_rule_ids=list(evaluation.failed_rule_ids),
        )


__all__ = ["RuleResultSchema", "RuleEvaluationSchema"]
