"""
recommendation/recommendations/reduce_excessive_dwell_time.py
--------------------------------------------------------------
Reduce-excessive-dwell-time recommendation (``EXPERIENCE``).

Reacts to the Business Logic Layer's excessive-dwell-time findings (average or
tail-percentile dwell too long) and recommends interventions to speed shoppers
through — a store-wide experience signal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from business import RuleResult, Severity
from business.rules.excessive_dwell_time import (
    RULE_ID as EXCESSIVE_DWELL_TIME_RULE_ID,
)

from recommendation.ports.models import (
    ProviderMetadata,
    RecommendationCategory,
    SuggestedAction,
)
from recommendation.recommendations.base import RenderedText, RuleBackedProvider

PROVIDER_ID = "reduce_excessive_dwell_time"


@dataclass(frozen=True, slots=True)
class ReduceExcessiveDwellTimeConfig:
    """
    Immutable configuration for :class:`ReduceExcessiveDwellTimeProvider`.

    Attributes:
        priority: Recommendation priority; higher is more urgent. Defaults to
            ``60``.
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
            Defaults to ``0.7``.
        severity: Optional :class:`~business.Severity` override; when ``None``
            (the default) the severity is inherited from the worst supporting
            finding.
        enabled: Whether the provider is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``priority`` is negative, ``confidence`` is outside
            ``[0, 1]``, or ``severity`` is not a :class:`~business.Severity`.
    """

    priority: int = 60
    confidence: float = 0.7
    severity: Optional[Severity] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.severity is not None and not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity or None")


class ReduceExcessiveDwellTimeProvider(RuleBackedProvider):
    """Recommends reducing excessive dwell time."""

    def __init__(
        self, config: ReduceExcessiveDwellTimeConfig | None = None
    ) -> None:
        self._config = (
            config if config is not None else ReduceExcessiveDwellTimeConfig()
        )
        metadata = ProviderMetadata(
            provider_id=PROVIDER_ID,
            title="Reduce excessive dwell time",
            category=RecommendationCategory.EXPERIENCE,
            default_severity=Severity.MEDIUM,
            priority=self._config.priority,
            confidence=self._config.confidence,
            description=(
                "Recommends interventions to reduce excessive shopper dwell "
                "time (slow checkout, confusing layout, or under-staffing)."
            ),
            enabled=self._config.enabled,
            source_rule_ids=(EXCESSIVE_DWELL_TIME_RULE_ID,),
            tags=("experience", "dwell_time"),
        )
        super().__init__(metadata, severity_override=self._config.severity)

    @property
    def config(self) -> ReduceExcessiveDwellTimeConfig:
        """The (immutable) configuration this provider was built with."""
        return self._config

    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        evidence = "; ".join(finding.message for finding in findings)
        return RenderedText(
            title="Reduce excessive dwell time",
            description=(
                "Shoppers are lingering longer than expected. Streamline "
                "checkout, clarify layout / signage, and add staff at the "
                "slowest points to reduce dwell time."
            ),
            rationale=f"Driven by business findings: {evidence}",
        )

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        return (
            SuggestedAction(
                action_id="speed_checkout",
                description="Add checkout capacity or self-service to cut queueing.",
            ),
            SuggestedAction(
                action_id="improve_wayfinding",
                description="Improve signage / layout so shoppers find items faster.",
            ),
        )


__all__ = [
    "ReduceExcessiveDwellTimeConfig",
    "ReduceExcessiveDwellTimeProvider",
    "PROVIDER_ID",
]
