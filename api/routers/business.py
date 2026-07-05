"""
api/routers/business.py
-----------------------
The ``GET /business/evaluation`` endpoint.

Delegates directly to the platform's :class:`~business.RuleEngine`. The router
evaluates no rule itself — it translates the request into an analytics window
(and optional rule-id filter) and projects the returned evaluation onto JSON.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from api.dependencies import RuleEngineDep
from api.models.params import BusinessParams
from api.schemas.business import RuleEvaluationSchema

router = APIRouter(prefix="/business", tags=["business"])


@router.get(
    "/evaluation",
    response_model=RuleEvaluationSchema,
    summary="Business rule evaluation",
    description=(
        "Evaluate the enabled business rules over the requested window. "
        "Supports an optional rule-id filter (`rule_id`)."
    ),
)
def get_evaluation(
    rule_engine: RuleEngineDep,
    params: Annotated[BusinessParams, Query()],
) -> RuleEvaluationSchema:
    """Return the business rule evaluation over the requested window."""
    evaluation = rule_engine.evaluate(
        params.to_window(), rule_ids=tuple(params.rule_id) or None
    )
    return RuleEvaluationSchema.from_domain(evaluation)


__all__ = ["router"]
