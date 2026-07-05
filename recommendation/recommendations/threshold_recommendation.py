"""
recommendation/recommendations/threshold_recommendation.py
-----------------------------------------------------------
Configurable, threshold-driven recommendation (``CUSTOM`` by default).

A single, general-purpose provider that reacts to a *configured* business rule
id — typically a namespaced ``ThresholdAlertRule`` (``"threshold_alert:<id>"``)
— and emits a fully configured recommendation (title, description, category,
priority, confidence, suggested actions). It lets an operator wire an actionable
recommendation to any custom threshold alert without writing a new provider
class — the Open/Closed extension point for the common "watch a number, then
recommend something" case.

Several threshold recommendations coexist because each carries a distinct
``recommendation_id`` that namespaces its ``provider_id`` as
``"threshold_recommendation:<recommendation_id>"``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from business import RuleResult, Severity

from recommendation.ports.models import (
    ProviderMetadata,
    RecommendationCategory,
    SuggestedAction,
)
from recommendation.recommendations.base import RenderedText, RuleBackedProvider

PROVIDER_ID_PREFIX = "threshold_recommendation"


@dataclass(frozen=True, slots=True)
class ThresholdRecommendationConfig:
    """
    Immutable configuration for one :class:`ThresholdRecommendationProvider`.

    Attributes:
        recommendation_id: A stable, non-empty identifier unique among the
            configured threshold recommendations; it namespaces the provider's
            ``provider_id`` as ``"threshold_recommendation:<recommendation_id>"``.
        source_rule_id: The business rule id whose findings trigger this
            recommendation (e.g. ``"threshold_alert:low_stock"``). Non-empty.
        title: The recommendation headline.
        description: The recommendation body.
        category: The :class:`RecommendationCategory` of emitted
            recommendations. Defaults to :attr:`RecommendationCategory.CUSTOM`.
        priority: Recommendation priority; higher is more urgent. Defaults to
            ``40``.
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
            Defaults to ``0.6``.
        severity: Optional :class:`~business.Severity` override; when ``None``
            (the default) the severity is inherited from the worst supporting
            finding.
        suggested_actions: Optional concrete steps to act on the recommendation.
        enabled: Whether the provider is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``recommendation_id`` / ``source_rule_id`` / ``title`` /
            ``description`` is empty, ``priority`` is negative, ``confidence`` is
            outside ``[0, 1]``, ``category`` is not a
            :class:`RecommendationCategory`, or ``severity`` is not a
            :class:`~business.Severity`.
    """

    recommendation_id: str
    source_rule_id: str
    title: str
    description: str
    category: RecommendationCategory = RecommendationCategory.CUSTOM
    priority: int = 40
    confidence: float = 0.6
    severity: Optional[Severity] = None
    suggested_actions: tuple[SuggestedAction, ...] = field(default=())
    enabled: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "suggested_actions", tuple(self.suggested_actions)
        )
        if not self.recommendation_id:
            raise ValueError("recommendation_id must be a non-empty string")
        if not self.source_rule_id:
            raise ValueError("source_rule_id must be a non-empty string")
        if not self.title:
            raise ValueError("title must be a non-empty string")
        if not self.description:
            raise ValueError("description must be a non-empty string")
        if not isinstance(self.category, RecommendationCategory):
            raise ValueError("category must be a RecommendationCategory")
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.severity is not None and not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity or None")


class ThresholdRecommendationProvider(RuleBackedProvider):
    """Emits a configured recommendation for a configured rule id's findings."""

    def __init__(self, config: ThresholdRecommendationConfig) -> None:
        if not isinstance(config, ThresholdRecommendationConfig):
            raise ValueError("config must be a ThresholdRecommendationConfig")
        self._config = config
        metadata = ProviderMetadata(
            provider_id=f"{PROVIDER_ID_PREFIX}:{config.recommendation_id}",
            title=config.title,
            category=config.category,
            default_severity=(
                config.severity if config.severity is not None else Severity.MEDIUM
            ),
            priority=config.priority,
            confidence=config.confidence,
            description=config.description,
            enabled=config.enabled,
            source_rule_ids=(config.source_rule_id,),
            tags=("custom", "threshold"),
        )
        super().__init__(metadata, severity_override=config.severity)

    @property
    def config(self) -> ThresholdRecommendationConfig:
        """The (immutable) configuration this provider was built with."""
        return self._config

    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        evidence = "; ".join(finding.message for finding in findings)
        return RenderedText(
            title=self._config.title,
            description=self._config.description,
            rationale=f"Driven by business findings: {evidence}",
        )

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        return self._config.suggested_actions


__all__ = [
    "ThresholdRecommendationConfig",
    "ThresholdRecommendationProvider",
    "PROVIDER_ID_PREFIX",
]
