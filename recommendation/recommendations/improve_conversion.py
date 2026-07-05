"""
recommendation/recommendations/improve_conversion.py
-----------------------------------------------------
Improve-conversion recommendation (``CONVERSION``).

Reacts to the Business Logic Layer's low-conversion findings (an unusually low
purchases / visitors rate on a meaningful sample) and recommends conversion
interventions. When a dashboard snapshot is supplied it is used to enrich the
recommendation with store-wide context.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from business import RuleResult, Severity
from business.rules.low_conversion import RULE_ID as LOW_CONVERSION_RULE_ID

from recommendation.ports.context import RecommendationContext
from recommendation.ports.models import (
    ProviderMetadata,
    RecommendationCategory,
    SuggestedAction,
)
from recommendation.recommendations.base import RenderedText, RuleBackedProvider

PROVIDER_ID = "improve_conversion"


@dataclass(frozen=True, slots=True)
class ImproveConversionConfig:
    """
    Immutable configuration for :class:`ImproveConversionProvider`.

    Attributes:
        priority: Recommendation priority; higher is more urgent. Defaults to
            ``70``.
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
            Defaults to ``0.75``.
        severity: Optional :class:`~business.Severity` override; when ``None``
            (the default) the severity is inherited from the worst supporting
            finding.
        enabled: Whether the provider is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``priority`` is negative, ``confidence`` is outside
            ``[0, 1]``, or ``severity`` is not a :class:`~business.Severity`.
    """

    priority: int = 70
    confidence: float = 0.75
    severity: Optional[Severity] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.severity is not None and not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity or None")


class ImproveConversionProvider(RuleBackedProvider):
    """Recommends conversion interventions for low-conversion windows."""

    def __init__(self, config: ImproveConversionConfig | None = None) -> None:
        self._config = (
            config if config is not None else ImproveConversionConfig()
        )
        metadata = ProviderMetadata(
            provider_id=PROVIDER_ID,
            title="Improve conversion",
            category=RecommendationCategory.CONVERSION,
            default_severity=Severity.MEDIUM,
            priority=self._config.priority,
            confidence=self._config.confidence,
            description=(
                "Recommends conversion interventions (staffing, layout, pricing, "
                "promotions) when the conversion rate is unusually low on a "
                "meaningful visitor sample."
            ),
            enabled=self._config.enabled,
            source_rule_ids=(LOW_CONVERSION_RULE_ID,),
            tags=("conversion", "sales"),
        )
        super().__init__(metadata, severity_override=self._config.severity)

    @property
    def config(self) -> ImproveConversionConfig:
        """The (immutable) configuration this provider was built with."""
        return self._config

    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        evidence = "; ".join(finding.message for finding in findings)
        return RenderedText(
            title="Improve conversion",
            description=(
                "Conversion is unusually low for the traffic observed. Review "
                "staffing at decision points, pricing, promotions, and product "
                "availability to convert more visitors into buyers."
            ),
            rationale=f"Driven by business findings: {evidence}",
        )

    def _build_metadata(
        self,
        context: RecommendationContext,
        subject: Optional[str],
        findings: tuple[RuleResult, ...],
    ) -> tuple[tuple[str, str], ...]:
        # Reuse the base metadata, then enrich with dashboard context when a
        # snapshot is supplied (presentation context, never recomputed here).
        items = dict(super()._build_metadata(context, subject, findings))
        snapshot = context.snapshot
        if snapshot is not None and snapshot.conversion is not None:
            items["store_conversion_rate"] = (
                f"{snapshot.conversion.conversion_rate:g}"
            )
        return tuple(items.items())

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        return (
            SuggestedAction(
                action_id="staff_decision_points",
                description="Add staff at high-intent decision points to assist buyers.",
            ),
            SuggestedAction(
                action_id="review_pricing_promotions",
                description="Review pricing and run targeted promotions.",
            ),
            SuggestedAction(
                action_id="check_stock",
                description="Verify popular items are in stock and well presented.",
            ),
        )


__all__ = [
    "ImproveConversionConfig",
    "ImproveConversionProvider",
    "PROVIDER_ID",
]
