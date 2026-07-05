"""
recommendation/ports/provider.py
---------------------------------
The :class:`RecommendationProvider` abstraction — the pluggable, independently
testable unit of the Recommendation Engine.

A provider is a small, self-contained policy that inspects a
:class:`~recommendation.ports.context.RecommendationContext` (the reused
``RuleEvaluation``, plus an optional ``DashboardSnapshot``) and emits zero or
more immutable :class:`~recommendation.ports.models.Recommendation` objects.
Providers are the platform's Open/Closed seam: a new recommendation type is a new
``RecommendationProvider`` registered with the engine, with no edit to the engine
or to any other provider.

Contract every provider must honour:

* **Read-only** — a provider only reads the context; it never mutates the rule
  evaluation, the dashboard snapshot, the engine, or any shared state. Given the
  same context it returns equal recommendations (referential transparency),
  which is what makes providers independently unit-testable with a hand-built
  context.
* **Reuse, not duplication** — a provider reacts to already-computed
  ``RuleResult`` findings; it never evaluates a business rule or computes a
  metric of its own.
* **Immutable output** — recommendations are
  :class:`~recommendation.ports.models.Recommendation` value objects stamped
  with the context's timestamp.
* **Deterministic** — for a given context a provider returns the same
  recommendations in the same order.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Sequence
from typing import Optional

from business import Severity

from recommendation.ports.context import RecommendationContext
from recommendation.ports.models import (
    ProviderMetadata,
    Recommendation,
    RecommendationCategory,
    SuggestedAction,
)


class RecommendationProvider(ABC):
    """
    Abstract, read-only recommendation provider over rule findings.

    Subclasses implement :attr:`metadata` (identity / category / default
    severity / priority / confidence) and :meth:`recommend` (the policy). The
    :meth:`recommendation` helper builds a consistent
    :class:`~recommendation.ports.models.Recommendation` from the provider's
    metadata and the context.
    """

    @property
    @abstractmethod
    def metadata(self) -> ProviderMetadata:
        """The provider's immutable identity and defaults."""
        raise NotImplementedError

    @property
    def provider_id(self) -> str:
        """The provider's stable, unique identifier (from :attr:`metadata`)."""
        return self.metadata.provider_id

    @property
    def source_rule_ids(self) -> frozenset[str]:
        """
        The business rule ids whose findings this provider reacts to.

        Defaults to the provider's :attr:`ProviderMetadata.source_rule_ids`.
        Providers that react to a family of rule ids (e.g. namespaced threshold
        alerts) may override :meth:`matches_rule` instead.
        """
        return frozenset(self.metadata.source_rule_ids)

    def matches_rule(self, rule_id: str) -> bool:
        """Whether a finding from ``rule_id`` is relevant to this provider."""
        return rule_id in self.source_rule_ids

    @property
    def requires_snapshot(self) -> bool:
        """
        Whether the provider needs a :class:`~dashboard.DashboardSnapshot`.

        The engine skips a provider that requires a snapshot when the caller
        supplied none. Defaults to ``False`` (most providers work from the rule
        evaluation alone and use the snapshot only when present).
        """
        return False

    @abstractmethod
    def recommend(
        self, context: RecommendationContext
    ) -> tuple[Recommendation, ...]:
        """
        Generate recommendations from ``context`` and return them.

        Args:
            context: The immutable evidence to evaluate (the reused
                ``RuleEvaluation`` and optional ``DashboardSnapshot``).

        Returns:
            A tuple of :class:`~recommendation.ports.models.Recommendation`
            objects in a deterministic order (empty when the provider has
            nothing to recommend). A provider must never mutate ``context``.
        """
        raise NotImplementedError

    # ── Recommendation helper (keeps construction consistent) ───────────────
    def recommendation(
        self,
        context: RecommendationContext,
        *,
        recommendation_id: str,
        title: str,
        description: str,
        rationale: str,
        supporting_rule_ids: Iterable[str],
        severity: Optional[Severity] = None,
        priority: Optional[int] = None,
        confidence: Optional[float] = None,
        category: Optional[RecommendationCategory] = None,
        suggested_actions: Sequence[SuggestedAction] = (),
        metadata: Iterable[tuple[str, str]] = (),
    ) -> Recommendation:
        """
        Build a :class:`~recommendation.ports.models.Recommendation`.

        Fills ``category`` / ``severity`` / ``priority`` / ``confidence`` from
        this provider's metadata (overridable per call) and stamps
        ``created_at`` from the context, so every recommendation a provider emits
        is consistent.

        Args:
            context: The context being evaluated (supplies the timestamp).
            recommendation_id: Stable, deterministic id for the recommendation.
            title: Short headline.
            description: What is recommended.
            rationale: Justification citing the supporting evidence.
            supporting_rule_ids: The rule ids backing the recommendation.
            severity: Overrides the provider's default severity when given.
            priority: Overrides the provider's default priority when given.
            confidence: Overrides the provider's default confidence when given.
            category: Overrides the provider's category when given.
            suggested_actions: Ordered concrete steps to act on it.
            metadata: Extra ``(key, value)`` context pairs.

        Returns:
            The immutable :class:`~recommendation.ports.models.Recommendation`.
        """
        meta = self.metadata
        return Recommendation(
            recommendation_id=recommendation_id,
            title=title,
            description=description,
            severity=severity if severity is not None else meta.default_severity,
            priority=priority if priority is not None else meta.priority,
            category=category if category is not None else meta.category,
            confidence=confidence if confidence is not None else meta.confidence,
            rationale=rationale,
            supporting_rule_ids=tuple(supporting_rule_ids),
            created_at=context.generated_at,
            suggested_actions=tuple(suggested_actions),
            metadata=tuple(metadata),
        )


__all__ = ["RecommendationProvider"]
