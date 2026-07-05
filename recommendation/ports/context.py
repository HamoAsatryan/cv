"""
recommendation/ports/context.py
--------------------------------
The :class:`RecommendationContext` — the immutable bundle a recommendation
provider evaluates against.

A context is the *only* thing a provider sees. It carries the Business Logic
Layer's :class:`~business.RuleEvaluation` (the findings to turn into
recommendations), the generation timestamp, and — optionally — the Dashboard
Layer's :class:`~dashboard.DashboardSnapshot` for presentation context. Because
both the evaluation and the snapshot are themselves immutable value objects and
the context is a frozen dataclass, a provider *cannot* mutate any upstream state
through it — recommendation generation is read-only by construction.

The context references only the Business Logic and Dashboard abstractions; it
never sees an ``EventRepository``, the Analytics Engine, a storage backend, or
SQL. The engine populates it by *reusing* an already-computed ``RuleEvaluation``
verbatim — the Recommendation Engine evaluates no rule and computes no analytics
of its own.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from business import RuleEvaluation, RuleResult
from dashboard import DashboardSnapshot


@dataclass(frozen=True, slots=True)
class RecommendationContext:
    """
    Immutable snapshot of the evidence a provider generates recommendations over.

    Attributes:
        evaluation: The reused :class:`~business.RuleEvaluation` whose findings
            drive the recommendations.
        generated_at: Timezone-aware UTC instant the context was assembled;
            providers stamp their recommendations with it so a whole pass agrees.
        snapshot: Optional reused :class:`~dashboard.DashboardSnapshot` supplying
            presentation context (store-wide conversion, zone statistics, …),
            or ``None`` when the caller supplied none.

    Raises:
        ValueError: ``evaluation`` is not a ``RuleEvaluation``, ``generated_at``
            is not timezone-aware, or ``snapshot`` is neither ``None`` nor a
            ``DashboardSnapshot``.
    """

    evaluation: RuleEvaluation
    generated_at: datetime
    snapshot: Optional[DashboardSnapshot] = None

    def __post_init__(self) -> None:
        if not isinstance(self.evaluation, RuleEvaluation):
            raise ValueError("evaluation must be a RuleEvaluation")
        if self.generated_at.tzinfo is None:
            raise ValueError("generated_at must be timezone-aware")
        if self.snapshot is not None and not isinstance(
            self.snapshot, DashboardSnapshot
        ):
            raise ValueError("snapshot must be a DashboardSnapshot or None")

    @property
    def has_snapshot(self) -> bool:
        """Whether a dashboard snapshot was supplied for presentation context."""
        return self.snapshot is not None

    @property
    def results(self) -> tuple[RuleResult, ...]:
        """Every finding in the evaluation, in deterministic order."""
        return self.evaluation.results

    def findings_for_rule(self, rule_id: str) -> tuple[RuleResult, ...]:
        """Return the findings produced by ``rule_id``, in evaluation order."""
        return self.evaluation.for_rule(rule_id)

    def findings_for_rules(
        self, rule_ids: Iterable[str]
    ) -> tuple[RuleResult, ...]:
        """
        Return the findings produced by any of ``rule_ids``, in evaluation order.

        Preserves the evaluation's deterministic finding order (not the order of
        ``rule_ids``), so a provider that reacts to several rules emits stable
        output.
        """
        wanted = frozenset(rule_ids)
        if not wanted:
            return ()
        return tuple(
            result
            for result in self.evaluation.results
            if result.rule_id in wanted
        )


__all__ = ["RecommendationContext"]
