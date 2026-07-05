"""
recommendation/recommendations/increase_staffing.py
----------------------------------------------------
Increase-staffing recommendation (``STAFFING``).

Reacts to the Business Logic Layer's queue-congestion and zone-overload findings
— a queue or zone under pressure is the classic signal that more floor staff are
needed there. One recommendation is emitted per affected zone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from business import RuleResult, Severity
from business.rules.queue_congestion import RULE_ID as QUEUE_CONGESTION_RULE_ID
from business.rules.zone_overload import RULE_ID as ZONE_OVERLOAD_RULE_ID

from recommendation.ports.models import (
    ProviderMetadata,
    RecommendationCategory,
    SuggestedAction,
)
from recommendation.recommendations.base import RenderedText, RuleBackedProvider

PROVIDER_ID = "increase_staffing"


@dataclass(frozen=True, slots=True)
class IncreaseStaffingConfig:
    """
    Immutable configuration for :class:`IncreaseStaffingProvider`.

    Attributes:
        priority: Recommendation priority; higher is more urgent. Defaults to
            ``80``.
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
            Defaults to ``0.8``.
        severity: Optional :class:`~business.Severity` override; when ``None``
            (the default) the severity is inherited from the worst supporting
            finding.
        enabled: Whether the provider is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``priority`` is negative, ``confidence`` is outside
            ``[0, 1]``, or ``severity`` is not a :class:`~business.Severity`.
    """

    priority: int = 80
    confidence: float = 0.8
    severity: Optional[Severity] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.severity is not None and not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity or None")


class IncreaseStaffingProvider(RuleBackedProvider):
    """Recommends adding staff to congested / overloaded zones."""

    def __init__(self, config: IncreaseStaffingConfig | None = None) -> None:
        self._config = config if config is not None else IncreaseStaffingConfig()
        metadata = ProviderMetadata(
            provider_id=PROVIDER_ID,
            title="Increase staffing",
            category=RecommendationCategory.STAFFING,
            default_severity=Severity.HIGH,
            priority=self._config.priority,
            confidence=self._config.confidence,
            description=(
                "Recommends allocating additional floor staff to zones that are "
                "congested or absorbing a disproportionate share of activity."
            ),
            enabled=self._config.enabled,
            source_rule_ids=(
                QUEUE_CONGESTION_RULE_ID,
                ZONE_OVERLOAD_RULE_ID,
            ),
            tags=("staffing", "operations"),
        )
        super().__init__(metadata, severity_override=self._config.severity)

    @property
    def config(self) -> IncreaseStaffingConfig:
        """The (immutable) configuration this provider was built with."""
        return self._config

    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        where = f"zone {subject!r}" if subject is not None else "the store floor"
        evidence = "; ".join(finding.message for finding in findings)
        return RenderedText(
            title=(
                f"Increase staffing in {subject!r}"
                if subject is not None
                else "Increase staffing on the floor"
            ),
            description=(
                f"Allocate additional staff to {where}; observed load indicates "
                "the current staffing level is insufficient to keep flow smooth."
            ),
            rationale=f"Driven by business findings: {evidence}",
        )

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        target = subject if subject is not None else "the affected area"
        return (
            SuggestedAction(
                action_id="reassign_staff",
                description=f"Reassign available staff to {target}.",
            ),
            SuggestedAction(
                action_id="call_backup",
                description="Call in on-call / break staff if load persists.",
            ),
        )


__all__ = ["IncreaseStaffingConfig", "IncreaseStaffingProvider", "PROVIDER_ID"]
