"""
api/routers/recommendations.py
------------------------------
The Recommendation endpoints: the full report and the high-priority subset.

Both handlers delegate to the platform's own read-side orchestration
(:meth:`~composition.RetailIntelligencePlatform.analyze`), which evaluates the
business rules and transforms them into recommendations using the platform's
services. The router generates no recommendation itself; the high-priority
endpoint merely reuses the report's own :meth:`by_priority` / :meth:`by_severity`
views to filter the already-computed recommendations.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from composition import PlatformLifecycleError
from recommendation import RecommendationReport

from api.dependencies import PlatformDep
from api.models.params import HighPriorityParams, RecommendationParams
from api.schemas.recommendations import RecommendationReportSchema

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


def _require_report(report: RecommendationReport | None) -> RecommendationReport:
    """Return ``report`` or raise 503 when recommendations are unavailable."""
    if report is None:
        raise PlatformLifecycleError(
            "recommendations are unavailable: the business and/or "
            "recommendation subsystem is disabled in this platform"
        )
    return report


@router.get(
    "",
    response_model=RecommendationReportSchema,
    summary="Actionable recommendations",
    description=(
        "Return the actionable recommendations derived from the business rule "
        "evaluation over the requested window."
    ),
)
def get_recommendations(
    platform: PlatformDep,
    params: Annotated[RecommendationParams, Query()],
) -> RecommendationReportSchema:
    """Return the full recommendation report over the requested window."""
    analysis = platform.analyze(params.to_window())
    report = _require_report(analysis.report)
    return RecommendationReportSchema.from_domain(report)


@router.get(
    "/high-priority",
    response_model=RecommendationReportSchema,
    summary="High-priority recommendations",
    description=(
        "Return only the recommendations at or above the requested minimum "
        "severity (default: high), ordered most-urgent first."
    ),
)
def get_high_priority_recommendations(
    platform: PlatformDep,
    params: Annotated[HighPriorityParams, Query()],
) -> RecommendationReportSchema:
    """Return the high-priority subset of the recommendation report."""
    analysis = platform.analyze(params.to_window())
    report = _require_report(analysis.report)
    high_priority = tuple(
        rec
        for rec in report.by_priority()
        if rec.severity.is_at_least(params.min_severity)
    )
    return RecommendationReportSchema.from_domain(
        report, recommendations=high_priority
    )


__all__ = ["router"]
