"""
recommendation/recommendations/optimize_inactive_zones.py
----------------------------------------------------------
Optimize-inactive-zones recommendation (``LAYOUT``).

Reacts to the Business Logic Layer's inactive-zone findings (expected zones with
too little activity) and recommends investigating / re-merchandising the dead
area. One recommendation is emitted per inactive zone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from business import RuleResult, Severity
from business.rules.inactive_zones import RULE_ID as INACTIVE_ZONES_RULE_ID

from recommendation.ports.models import (
    ProviderMetadata,
    RecommendationCategory,
    SuggestedAction,
)
from recommendation.recommendations.base import RenderedText, RuleBackedProvider

PROVIDER_ID = "optimize_inactive_zones"


@dataclass(frozen=True, slots=True)
class OptimizeInactiveZonesConfig:
    """
    Immutable configuration for :class:`OptimizeInactiveZonesProvider`.

    Attributes:
        priority: Recommendation priority; higher is more urgent. Defaults to
            ``50``.
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
            Defaults to ``0.65``.
        severity: Optional :class:`~business.Severity` override; when ``None``
            (the default) the severity is inherited from the worst supporting
            finding.
        enabled: Whether the provider is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``priority`` is negative, ``confidence`` is outside
            ``[0, 1]``, or ``severity`` is not a :class:`~business.Severity`.
    """

    priority: int = 50
    confidence: float = 0.65
    severity: Optional[Severity] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.severity is not None and not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity or None")


class OptimizeInactiveZonesProvider(RuleBackedProvider):
    """Recommends optimizing zones that recorded too little activity."""

    def __init__(
        self, config: OptimizeInactiveZonesConfig | None = None
    ) -> None:
        self._config = (
            config if config is not None else OptimizeInactiveZonesConfig()
        )
        metadata = ProviderMetadata(
            provider_id=PROVIDER_ID,
            title="Optimize inactive zones",
            category=RecommendationCategory.LAYOUT,
            default_severity=Severity.MEDIUM,
            priority=self._config.priority,
            confidence=self._config.confidence,
            description=(
                "Recommends investigating and re-merchandising expected zones "
                "that recorded fewer events than the store expects (a possible "
                "camera outage, blocked aisle, or dead area)."
            ),
            enabled=self._config.enabled,
            source_rule_ids=(INACTIVE_ZONES_RULE_ID,),
            tags=("layout", "merchandising"),
        )
        super().__init__(metadata, severity_override=self._config.severity)

    @property
    def config(self) -> OptimizeInactiveZonesConfig:
        """The (immutable) configuration this provider was built with."""
        return self._config

    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        where = f"zone {subject!r}" if subject is not None else "the flagged zone"
        evidence = "; ".join(finding.message for finding in findings)
        return RenderedText(
            title=(
                f"Optimize inactive zone {subject!r}"
                if subject is not None
                else "Optimize inactive zone"
            ),
            description=(
                f"Investigate {where}: it recorded far less activity than "
                "expected. Check for a camera outage or blocked access, then "
                "consider re-merchandising or re-routing traffic to it."
            ),
            rationale=f"Driven by business findings: {evidence}",
        )

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        return (
            SuggestedAction(
                action_id="check_camera",
                description="Confirm the zone's camera is online and unobstructed.",
            ),
            SuggestedAction(
                action_id="review_layout",
                description="Review layout / signage that may be diverting traffic.",
            ),
            SuggestedAction(
                action_id="remerchandise",
                description="Consider re-merchandising the zone to draw visitors.",
            ),
        )


__all__ = [
    "OptimizeInactiveZonesConfig",
    "OptimizeInactiveZonesProvider",
    "PROVIDER_ID",
]
