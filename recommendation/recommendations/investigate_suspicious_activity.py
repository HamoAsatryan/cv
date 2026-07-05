"""
recommendation/recommendations/investigate_suspicious_activity.py
------------------------------------------------------------------
Investigate-suspicious-activity recommendation (``SECURITY``).

Reacts to the Business Logic Layer's suspicious-activity findings (purchases
implausibly meeting or exceeding recorded visitors) and recommends a security /
data-integrity investigation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from business import RuleResult, Severity
from business.rules.suspicious_activity import RULE_ID as SUSPICIOUS_ACTIVITY_RULE_ID

from recommendation.ports.models import (
    ProviderMetadata,
    RecommendationCategory,
    SuggestedAction,
)
from recommendation.recommendations.base import RenderedText, RuleBackedProvider

PROVIDER_ID = "investigate_suspicious_activity"


@dataclass(frozen=True, slots=True)
class InvestigateSuspiciousActivityConfig:
    """
    Immutable configuration for :class:`InvestigateSuspiciousActivityProvider`.

    Attributes:
        priority: Recommendation priority; higher is more urgent. Defaults to
            ``100`` (the highest built-in priority).
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
            Defaults to ``0.9``.
        severity: Optional :class:`~business.Severity` override; when ``None``
            (the default) the severity is inherited from the worst supporting
            finding.
        enabled: Whether the provider is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``priority`` is negative, ``confidence`` is outside
            ``[0, 1]``, or ``severity`` is not a :class:`~business.Severity`.
    """

    priority: int = 100
    confidence: float = 0.9
    severity: Optional[Severity] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.severity is not None and not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity or None")


class InvestigateSuspiciousActivityProvider(RuleBackedProvider):
    """Recommends investigating flagged suspicious activity."""

    def __init__(
        self, config: InvestigateSuspiciousActivityConfig | None = None
    ) -> None:
        self._config = (
            config
            if config is not None
            else InvestigateSuspiciousActivityConfig()
        )
        metadata = ProviderMetadata(
            provider_id=PROVIDER_ID,
            title="Investigate suspicious activity",
            category=RecommendationCategory.SECURITY,
            default_severity=Severity.CRITICAL,
            priority=self._config.priority,
            confidence=self._config.confidence,
            description=(
                "Recommends a security / data-integrity investigation when "
                "recorded purchases implausibly meet or exceed recorded "
                "visitors."
            ),
            enabled=self._config.enabled,
            source_rule_ids=(SUSPICIOUS_ACTIVITY_RULE_ID,),
            tags=("security", "anomaly"),
        )
        super().__init__(metadata, severity_override=self._config.severity)

    @property
    def config(self) -> InvestigateSuspiciousActivityConfig:
        """The (immutable) configuration this provider was built with."""
        return self._config

    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        evidence = "; ".join(finding.message for finding in findings)
        return RenderedText(
            title="Investigate suspicious activity",
            description=(
                "Investigate the flagged window for possible theft, fraud, or "
                "missing entry detections before trusting downstream metrics."
            ),
            rationale=f"Driven by business findings: {evidence}",
        )

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        return (
            SuggestedAction(
                action_id="review_footage",
                description="Review camera footage for the flagged window.",
            ),
            SuggestedAction(
                action_id="verify_sensors",
                description=(
                    "Verify entry-counting sensors are functioning correctly."
                ),
            ),
            SuggestedAction(
                action_id="reconcile_pos",
                description="Reconcile point-of-sale records against entries.",
            ),
        )


__all__ = [
    "InvestigateSuspiciousActivityConfig",
    "InvestigateSuspiciousActivityProvider",
    "PROVIDER_ID",
]
