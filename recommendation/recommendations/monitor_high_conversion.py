"""
recommendation/recommendations/monitor_high_conversion.py
----------------------------------------------------------
Monitor-high-conversion-anomaly recommendation (``MONITORING``).

Reacts to the Business Logic Layer's high-conversion findings (an unusually high
but still plausible purchases / visitors rate). This is a positive but anomalous
signal worth watching — the recommendation is to monitor and, if it holds,
capitalise on whatever is driving it (a successful promotion, a peak hour).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from business import RuleResult, Severity
from business.rules.high_conversion import RULE_ID as HIGH_CONVERSION_RULE_ID

from recommendation.ports.models import (
    ProviderMetadata,
    RecommendationCategory,
    SuggestedAction,
)
from recommendation.recommendations.base import RenderedText, RuleBackedProvider

PROVIDER_ID = "monitor_high_conversion"


@dataclass(frozen=True, slots=True)
class MonitorHighConversionConfig:
    """
    Immutable configuration for :class:`MonitorHighConversionProvider`.

    Attributes:
        priority: Recommendation priority; higher is more urgent. Defaults to
            ``30``.
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
            Defaults to ``0.6``.
        severity: Optional :class:`~business.Severity` override; when ``None``
            (the default) the severity is inherited from the worst supporting
            finding.
        enabled: Whether the provider is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``priority`` is negative, ``confidence`` is outside
            ``[0, 1]``, or ``severity`` is not a :class:`~business.Severity`.
    """

    priority: int = 30
    confidence: float = 0.6
    severity: Optional[Severity] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.severity is not None and not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity or None")


class MonitorHighConversionProvider(RuleBackedProvider):
    """Recommends monitoring an unusually high conversion anomaly."""

    def __init__(
        self, config: MonitorHighConversionConfig | None = None
    ) -> None:
        self._config = (
            config if config is not None else MonitorHighConversionConfig()
        )
        metadata = ProviderMetadata(
            provider_id=PROVIDER_ID,
            title="Monitor high conversion anomaly",
            category=RecommendationCategory.MONITORING,
            default_severity=Severity.INFO,
            priority=self._config.priority,
            confidence=self._config.confidence,
            description=(
                "Recommends monitoring an unusually high (but plausible) "
                "conversion rate and capitalising on its driver if it persists."
            ),
            enabled=self._config.enabled,
            source_rule_ids=(HIGH_CONVERSION_RULE_ID,),
            tags=("monitoring", "conversion"),
        )
        super().__init__(metadata, severity_override=self._config.severity)

    @property
    def config(self) -> MonitorHighConversionConfig:
        """The (immutable) configuration this provider was built with."""
        return self._config

    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        evidence = "; ".join(finding.message for finding in findings)
        return RenderedText(
            title="Monitor high conversion anomaly",
            description=(
                "Conversion is unusually high for this window. Monitor it to "
                "confirm it is genuine, identify the driver (promotion, peak "
                "hour), and replicate it if it holds."
            ),
            rationale=f"Driven by business findings: {evidence}",
        )

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        return (
            SuggestedAction(
                action_id="confirm_data",
                description="Confirm the spike is genuine and not a data artefact.",
            ),
            SuggestedAction(
                action_id="identify_driver",
                description="Identify the driver (promotion, staffing, timing).",
            ),
        )


__all__ = [
    "MonitorHighConversionConfig",
    "MonitorHighConversionProvider",
    "PROVIDER_ID",
]
