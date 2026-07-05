"""
api/schemas/recommendations.py
------------------------------
Response schemas for the Recommendation endpoints.

Mirrors :class:`~recommendation.RecommendationReport`,
:class:`~recommendation.Recommendation`, and
:class:`~recommendation.SuggestedAction`. Severity is reused from the business
layer; category is projected onto the recommendation-category string values.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from business import Severity
from recommendation import (
    Recommendation,
    RecommendationCategory,
    RecommendationReport,
    SuggestedAction,
)


class SuggestedActionSchema(BaseModel):
    """Wire representation of a :class:`~recommendation.SuggestedAction`."""

    model_config = ConfigDict(frozen=True)

    action_id: str
    description: str

    @classmethod
    def from_domain(cls, action: SuggestedAction) -> "SuggestedActionSchema":
        return cls(action_id=action.action_id, description=action.description)


class RecommendationSchema(BaseModel):
    """Wire representation of a :class:`~recommendation.Recommendation`."""

    model_config = ConfigDict(frozen=True)

    recommendation_id: str
    title: str
    description: str
    severity: Severity
    priority: int
    category: RecommendationCategory
    confidence: float
    rationale: str
    supporting_rule_ids: list[str]
    created_at: datetime
    suggested_actions: list[SuggestedActionSchema]
    metadata: dict[str, str] = Field(description="String context pairs.")

    @classmethod
    def from_domain(cls, rec: Recommendation) -> "RecommendationSchema":
        return cls(
            recommendation_id=rec.recommendation_id,
            title=rec.title,
            description=rec.description,
            severity=rec.severity,
            priority=rec.priority,
            category=rec.category,
            confidence=rec.confidence,
            rationale=rec.rationale,
            supporting_rule_ids=list(rec.supporting_rule_ids),
            created_at=rec.created_at,
            suggested_actions=[
                SuggestedActionSchema.from_domain(a) for a in rec.suggested_actions
            ],
            metadata=rec.metadata_map,
        )


class RecommendationReportSchema(BaseModel):
    """Wire representation of a :class:`~recommendation.RecommendationReport`."""

    model_config = ConfigDict(frozen=True)

    generated_at: datetime
    is_empty: bool
    worst_severity: Severity | None
    recommendations: list[RecommendationSchema]
    executed_provider_ids: list[str]
    skipped_provider_ids: list[str]

    @classmethod
    def from_domain(
        cls,
        report: RecommendationReport,
        *,
        recommendations: tuple[Recommendation, ...] | None = None,
    ) -> "RecommendationReportSchema":
        """
        Project a :class:`~recommendation.RecommendationReport` onto its wire shape.

        Args:
            report: The report to project.
            recommendations: Optional pre-ordered / pre-filtered view of the
                report's recommendations (e.g. the high-priority subset). When
                ``None``, the report's own order is used. The engine's
                already-computed recommendations are reused verbatim either way.
        """
        recs = (
            recommendations
            if recommendations is not None
            else report.recommendations
        )
        return cls(
            generated_at=report.generated_at,
            is_empty=not recs,
            worst_severity=report.worst_severity,
            recommendations=[RecommendationSchema.from_domain(r) for r in recs],
            executed_provider_ids=list(report.executed_provider_ids),
            skipped_provider_ids=list(report.skipped_provider_ids),
        )


__all__ = [
    "SuggestedActionSchema",
    "RecommendationSchema",
    "RecommendationReportSchema",
]
