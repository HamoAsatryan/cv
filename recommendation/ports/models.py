"""
recommendation/ports/models.py
-------------------------------
The Recommendation Engine's immutable value objects: the
:class:`RecommendationCategory` enumeration, the :class:`SuggestedAction` a
recommendation may carry, the :class:`ProviderMetadata` descriptor, the
:class:`Recommendation` DTO itself, and the aggregated
:class:`RecommendationReport` the engine returns.

Design intent (PLATFORM_ARCHITECTURE §1.5/§1.6):

* **Immutable & thread-safe** — every model is a frozen, slotted dataclass of
  immutable fields, so a recommendation can be safely handed to another thread,
  cached, compared, or hashed without any risk of mutation.
* **Reuse, never duplicate** — the models reuse the Business Logic Layer's
  :class:`~business.Severity` for urgency, so the recommendation domain never
  invents a parallel severity scale. Recommendations are *derived from*
  ``RuleResult`` findings; the engine performs no analytics and evaluates no
  rule of its own.
* **Backend-neutral** — the models reference only the ``Severity`` business
  abstraction; no storage, query, database, analytics, or event-bus type
  appears here.
* **Deterministic** — collections are normalised to sorted tuples so equality,
  ordering, and hashing are stable across runs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional

from business import Severity, worst_severity


class RecommendationCategory(Enum):
    """
    The operational domain a recommendation belongs to.

    Categories group recommendations for routing / reporting (e.g. a floor
    manager subscribes to ``STAFFING`` and ``CHECKOUT``, a security desk to
    ``SECURITY``, a merchandiser to ``LAYOUT``). ``CUSTOM`` is reserved for
    configurable, threshold-driven recommendations that do not fit a built-in
    domain.
    """

    STAFFING = "staffing"
    CHECKOUT = "checkout"
    SECURITY = "security"
    LAYOUT = "layout"
    EXPERIENCE = "experience"
    CONVERSION = "conversion"
    MONITORING = "monitoring"
    CUSTOM = "custom"


@dataclass(frozen=True, slots=True)
class SuggestedAction:
    """
    Immutable, concrete step an operator can take to act on a recommendation.

    Attributes:
        action_id: Stable, non-empty identifier of the action within a
            recommendation (used for ordering / referencing).
        description: Human-readable description of the step to take.

    Raises:
        ValueError: ``action_id`` or ``description`` is empty.
    """

    action_id: str
    description: str

    def __post_init__(self) -> None:
        if not self.action_id:
            raise ValueError("action_id must be a non-empty string")
        if not self.description:
            raise ValueError("description must be a non-empty string")


@dataclass(frozen=True, slots=True)
class ProviderMetadata:
    """
    Immutable descriptor of a recommendation provider's identity and defaults.

    Attributes:
        provider_id: Stable, unique identifier of the provider within an engine
            (used to enable / disable and to namespace recommendation ids).
            Non-empty.
        title: Human-readable provider name / headline used for its
            recommendations.
        category: The :class:`RecommendationCategory` the provider's
            recommendations belong to.
        default_severity: The fallback :class:`~business.Severity` used when a
            recommendation's supporting findings carry no severity to inherit.
        priority: The provider's configurable priority; higher values are more
            urgent. Stamped onto every recommendation the provider emits.
        confidence: The provider's configurable confidence (a fraction in
            ``[0, 1]``) that the recommendation is warranted. Stamped onto every
            recommendation the provider emits.
        description: Human-readable explanation of what the provider recommends.
        enabled: Whether the provider is active by default when registered with
            an engine. A disabled provider is registered but not run until it is
            enabled. Defaults to ``True``.
        source_rule_ids: The business rule ids whose findings this provider
            reacts to, for introspection / documentation.
        tags: Free-form, immutable labels for routing / filtering.

    Raises:
        ValueError: ``provider_id`` or ``title`` is empty, ``category`` is not a
            :class:`RecommendationCategory`, ``default_severity`` is not a
            :class:`~business.Severity`, ``priority`` is negative, or
            ``confidence`` is outside ``[0, 1]`` / non-finite.
    """

    provider_id: str
    title: str
    category: RecommendationCategory
    default_severity: Severity
    priority: int
    confidence: float
    description: str = ""
    enabled: bool = True
    source_rule_ids: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "source_rule_ids", tuple(self.source_rule_ids)
        )
        object.__setattr__(self, "tags", tuple(self.tags))
        object.__setattr__(self, "confidence", float(self.confidence))

        if not self.provider_id:
            raise ValueError("provider_id must be a non-empty string")
        if not self.title:
            raise ValueError("title must be a non-empty string")
        if not isinstance(self.category, RecommendationCategory):
            raise ValueError("category must be a RecommendationCategory")
        if not isinstance(self.default_severity, Severity):
            raise ValueError("default_severity must be a Severity")
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not math.isfinite(self.confidence):
            raise ValueError("confidence must be finite")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")


@dataclass(frozen=True, slots=True)
class Recommendation:
    """
    Immutable, actionable recommendation derived from rule findings.

    A recommendation is a value object: producing one never mutates a provider,
    the engine, the rule evaluation, or the dashboard snapshot it was derived
    from, and the returned object never changes afterwards.

    Attributes:
        recommendation_id: Stable, deterministic identifier of the
            recommendation within a report (namespaced by the producing
            provider, and by subject when the recommendation is about a specific
            entity). Non-empty.
        title: Short, human-readable headline.
        description: Human-readable description of what is recommended.
        severity: The :class:`~business.Severity` of the recommendation
            (inherited from the worst supporting finding, or the provider's
            default).
        priority: Configurable priority; higher values are more urgent.
        category: The :class:`RecommendationCategory` of the recommendation.
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
        rationale: Human-readable justification citing the supporting evidence.
        supporting_rule_ids: Ascending, de-duplicated business rule ids whose
            findings support this recommendation.
        created_at: Timezone-aware UTC instant the recommendation was produced
            (the report's generation timestamp, so a whole report agrees).
        suggested_actions: Ordered, optional concrete :class:`SuggestedAction`
            steps to act on the recommendation.
        metadata: Ascending ``(key, value)`` string context pairs (e.g. the
            subject, supporting metrics), sorted by key so the recommendation
            stays deterministic and hashable.

    Raises:
        ValueError: ``recommendation_id`` / ``title`` / ``description`` /
            ``rationale`` is empty, ``severity`` / ``category`` are the wrong
            type, ``priority`` is negative, ``confidence`` is outside ``[0, 1]``
            / non-finite, or ``created_at`` is not timezone-aware.
    """

    recommendation_id: str
    title: str
    description: str
    severity: Severity
    priority: int
    category: RecommendationCategory
    confidence: float
    rationale: str
    supporting_rule_ids: tuple[str, ...]
    created_at: datetime
    suggested_actions: tuple[SuggestedAction, ...] = ()
    metadata: tuple[tuple[str, str], ...] = field(default=())

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "supporting_rule_ids",
            tuple(sorted({str(rule_id) for rule_id in self.supporting_rule_ids})),
        )
        object.__setattr__(
            self, "suggested_actions", tuple(self.suggested_actions)
        )
        object.__setattr__(
            self,
            "metadata",
            tuple(
                sorted(
                    ((str(key), str(value)) for key, value in self.metadata),
                    key=lambda pair: pair[0],
                )
            ),
        )
        object.__setattr__(self, "confidence", float(self.confidence))

        if not self.recommendation_id:
            raise ValueError("recommendation_id must be a non-empty string")
        if not self.title:
            raise ValueError("title must be a non-empty string")
        if not self.description:
            raise ValueError("description must be a non-empty string")
        if not self.rationale:
            raise ValueError("rationale must be a non-empty string")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")
        if not isinstance(self.category, RecommendationCategory):
            raise ValueError("category must be a RecommendationCategory")
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not math.isfinite(self.confidence):
            raise ValueError("confidence must be finite")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")

    def supports_rule(self, rule_id: str) -> bool:
        """Whether ``rule_id`` is among this recommendation's supporting rules."""
        return rule_id in self.supporting_rule_ids

    @property
    def metadata_map(self) -> dict[str, str]:
        """The metadata as a plain ``{key: value}`` dict (a fresh copy)."""
        return {key: value for key, value in self.metadata}


@dataclass(frozen=True, slots=True)
class RecommendationReport:
    """
    Immutable result of one recommendation-generation pass.

    Bundles every recommendation produced by the enabled providers over a single
    :class:`~business.RuleEvaluation`, together with which providers ran and
    which were skipped (because they had no matching findings, or required a
    dashboard snapshot that was not supplied). The recommendations preserve
    deterministic provider-execution order.

    Attributes:
        generated_at: Timezone-aware UTC instant the pass was produced (shared
            by every recommendation's :attr:`Recommendation.created_at`).
        recommendations: The recommendations, in deterministic
            provider-execution order.
        executed_provider_ids: Provider ids that produced at least one
            recommendation this pass, in order.
        skipped_provider_ids: Enabled provider ids that produced nothing this
            pass (no matching findings or missing required context), in order.

    Raises:
        ValueError: ``generated_at`` is not timezone-aware.
    """

    generated_at: datetime
    recommendations: tuple[Recommendation, ...]
    executed_provider_ids: tuple[str, ...] = ()
    skipped_provider_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "recommendations", tuple(self.recommendations)
        )
        object.__setattr__(
            self, "executed_provider_ids", tuple(self.executed_provider_ids)
        )
        object.__setattr__(
            self, "skipped_provider_ids", tuple(self.skipped_provider_ids)
        )
        if self.generated_at.tzinfo is None:
            raise ValueError("generated_at must be timezone-aware")

    @property
    def is_empty(self) -> bool:
        """Whether no provider produced a recommendation this pass."""
        return not self.recommendations

    @property
    def worst_severity(self) -> Optional[Severity]:
        """The most urgent severity across all recommendations, or ``None``."""
        return worst_severity(
            *(rec.severity for rec in self.recommendations)
        )

    def by_category(
        self, category: RecommendationCategory
    ) -> tuple[Recommendation, ...]:
        """Return the recommendations in ``category``, in order."""
        return tuple(
            rec for rec in self.recommendations if rec.category is category
        )

    def by_severity(
        self, minimum: Severity = Severity.INFO
    ) -> tuple[Recommendation, ...]:
        """Return the recommendations whose severity is at least ``minimum``."""
        return tuple(
            rec
            for rec in self.recommendations
            if rec.severity.is_at_least(minimum)
        )

    def supporting_rule(self, rule_id: str) -> tuple[Recommendation, ...]:
        """Return the recommendations supported by ``rule_id``, in order."""
        return tuple(
            rec for rec in self.recommendations if rec.supports_rule(rule_id)
        )

    def by_priority(self) -> tuple[Recommendation, ...]:
        """
        Return the recommendations most-urgent first.

        Sorted by descending priority, then descending severity, then ascending
        ``recommendation_id`` — a total, deterministic order independent of
        provider-execution order.
        """
        return tuple(
            sorted(
                self.recommendations,
                key=lambda rec: (
                    -rec.priority,
                    -rec.severity.level,
                    rec.recommendation_id,
                ),
            )
        )


__all__ = [
    "RecommendationCategory",
    "SuggestedAction",
    "ProviderMetadata",
    "Recommendation",
    "RecommendationReport",
]
