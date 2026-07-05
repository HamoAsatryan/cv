"""
recommendation/recommendations/base.py
---------------------------------------
Shared implementation for the built-in, rule-backed recommendation providers.

Every built-in provider reacts to the findings of one or more business rules and
turns them into recommendations. :class:`RuleBackedProvider` factors out the
common machinery so each concrete provider only has to describe *what* it
recommends (its wording and suggested actions), never *how* the findings are
selected, grouped, and stamped:

* it selects the findings whose ``rule_id`` this provider reacts to, preserving
  the evaluation's deterministic order;
* it groups them by ``subject`` (the entity a finding is about — e.g. a zone —
  or ``None`` for a store-wide finding), so one recommendation is emitted per
  affected subject, in a deterministic order (store-wide first, then subjects in
  ascending name order);
* it inherits each recommendation's severity from the worst supporting finding
  (reusing :func:`business.worst_severity`) unless a configured override is set;
* it attaches deterministic metadata (subject, finding count, the supporting
  findings' metrics, and — when a dashboard snapshot is supplied — store-wide
  context).

This reuse-not-duplication design keeps every provider a thin, testable policy
over the Business Logic Layer's output.
"""

from __future__ import annotations

from abc import abstractmethod
from dataclasses import dataclass
from typing import Optional

from business import RuleResult, Severity, worst_severity

from recommendation.ports.context import RecommendationContext
from recommendation.ports.models import (
    ProviderMetadata,
    Recommendation,
    SuggestedAction,
)
from recommendation.ports.provider import RecommendationProvider


@dataclass(frozen=True, slots=True)
class RenderedText:
    """The human-readable wording of a single recommendation."""

    title: str
    description: str
    rationale: str


def _format_number(value: float) -> str:
    """Format a metric value compactly and deterministically for metadata."""
    return f"{value:g}"


class RuleBackedProvider(RecommendationProvider):
    """
    Base class for a provider that reacts to one or more business rules.

    Args:
        metadata: The provider's immutable identity and defaults.
        severity_override: When set, every recommendation carries this severity
            instead of inheriting it from the supporting findings.
    """

    def __init__(
        self,
        metadata: ProviderMetadata,
        *,
        severity_override: Optional[Severity] = None,
    ) -> None:
        self._metadata = metadata
        self._severity_override = severity_override

    @property
    def metadata(self) -> ProviderMetadata:
        return self._metadata

    def recommend(
        self, context: RecommendationContext
    ) -> tuple[Recommendation, ...]:
        findings = context.findings_for_rules(self.source_rule_ids)
        if not findings:
            return ()
        return tuple(
            self._build(context, subject, group)
            for subject, group in self._group_by_subject(findings)
        )

    # ── Deterministic grouping by subject ───────────────────────────────────
    @staticmethod
    def _group_by_subject(
        findings: tuple[RuleResult, ...],
    ) -> tuple[tuple[Optional[str], tuple[RuleResult, ...]], ...]:
        buckets: dict[Optional[str], list[RuleResult]] = {}
        for finding in findings:
            buckets.setdefault(finding.subject, []).append(finding)
        ordered_subjects = sorted(
            buckets, key=lambda subject: (subject is not None, subject or "")
        )
        return tuple(
            (subject, tuple(buckets[subject])) for subject in ordered_subjects
        )

    # ── Recommendation assembly ─────────────────────────────────────────────
    def _build(
        self,
        context: RecommendationContext,
        subject: Optional[str],
        findings: tuple[RuleResult, ...],
    ) -> Recommendation:
        rendered = self._render(subject, findings)
        recommendation_id = (
            self.provider_id
            if subject is None
            else f"{self.provider_id}:{subject}"
        )
        return self.recommendation(
            context,
            recommendation_id=recommendation_id,
            title=rendered.title,
            description=rendered.description,
            rationale=rendered.rationale,
            supporting_rule_ids={finding.rule_id for finding in findings},
            severity=self._severity_for(findings),
            suggested_actions=self._suggested_actions(subject, findings),
            metadata=self._build_metadata(context, subject, findings),
        )

    def _severity_for(self, findings: tuple[RuleResult, ...]) -> Severity:
        if self._severity_override is not None:
            return self._severity_override
        derived = worst_severity(*(finding.severity for finding in findings))
        return derived if derived is not None else self.metadata.default_severity

    def _build_metadata(
        self,
        context: RecommendationContext,
        subject: Optional[str],
        findings: tuple[RuleResult, ...],
    ) -> tuple[tuple[str, str], ...]:
        items: dict[str, str] = {"finding_count": str(len(findings))}
        if subject is not None:
            items["subject"] = subject
        for finding in findings:
            for name, value in finding.metrics:
                items[f"{finding.rule_id}.{name}"] = _format_number(value)
        snapshot = context.snapshot
        if snapshot is not None and snapshot.conversion is not None:
            items["store_visitors"] = str(snapshot.conversion.visitors)
        return tuple(items.items())

    # ── Subclass hooks ──────────────────────────────────────────────────────
    @abstractmethod
    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        """Produce the wording for the recommendation about ``subject``."""
        raise NotImplementedError

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        """Optional concrete steps to act on the recommendation."""
        return ()


__all__ = ["RuleBackedProvider", "RenderedText", "_format_number"]
