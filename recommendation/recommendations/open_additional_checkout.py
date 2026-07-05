"""
recommendation/recommendations/open_additional_checkout.py
-----------------------------------------------------------
Open-additional-checkout recommendation (``CHECKOUT``).

Reacts to the Business Logic Layer's queue-congestion findings — a congested
checkout / queue zone is the canonical "open another till" signal. One
recommendation is emitted per congested queue zone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from business import RuleResult, Severity
from business.rules.queue_congestion import RULE_ID as QUEUE_CONGESTION_RULE_ID

from recommendation.ports.models import (
    ProviderMetadata,
    RecommendationCategory,
    SuggestedAction,
)
from recommendation.recommendations.base import RenderedText, RuleBackedProvider

PROVIDER_ID = "open_additional_checkout"


@dataclass(frozen=True, slots=True)
class OpenAdditionalCheckoutConfig:
    """
    Immutable configuration for :class:`OpenAdditionalCheckoutProvider`.

    Attributes:
        priority: Recommendation priority; higher is more urgent. Defaults to
            ``90``.
        confidence: Confidence the recommendation is warranted (``[0, 1]``).
            Defaults to ``0.85``.
        severity: Optional :class:`~business.Severity` override; when ``None``
            (the default) the severity is inherited from the worst supporting
            finding.
        enabled: Whether the provider is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``priority`` is negative, ``confidence`` is outside
            ``[0, 1]``, or ``severity`` is not a :class:`~business.Severity`.
    """

    priority: int = 90
    confidence: float = 0.85
    severity: Optional[Severity] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.priority < 0:
            raise ValueError("priority must be non-negative")
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError("confidence must be within [0, 1]")
        if self.severity is not None and not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity or None")


class OpenAdditionalCheckoutProvider(RuleBackedProvider):
    """Recommends opening another checkout for congested queue zones."""

    def __init__(
        self, config: OpenAdditionalCheckoutConfig | None = None
    ) -> None:
        self._config = (
            config if config is not None else OpenAdditionalCheckoutConfig()
        )
        metadata = ProviderMetadata(
            provider_id=PROVIDER_ID,
            title="Open additional checkout",
            category=RecommendationCategory.CHECKOUT,
            default_severity=Severity.HIGH,
            priority=self._config.priority,
            confidence=self._config.confidence,
            description=(
                "Recommends opening an additional checkout / till when a queue "
                "zone's observed load has reached the congestion ceiling."
            ),
            enabled=self._config.enabled,
            source_rule_ids=(QUEUE_CONGESTION_RULE_ID,),
            tags=("checkout", "operations"),
        )
        super().__init__(metadata, severity_override=self._config.severity)

    @property
    def config(self) -> OpenAdditionalCheckoutConfig:
        """The (immutable) configuration this provider was built with."""
        return self._config

    def _render(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> RenderedText:
        where = f"the {subject!r} queue" if subject is not None else "the queue"
        evidence = "; ".join(finding.message for finding in findings)
        return RenderedText(
            title=(
                f"Open an additional checkout for {subject!r}"
                if subject is not None
                else "Open an additional checkout"
            ),
            description=(
                f"Open another checkout to relieve {where}; congestion is at or "
                "above the acceptable ceiling and wait times will grow."
            ),
            rationale=f"Driven by business findings: {evidence}",
        )

    def _suggested_actions(
        self, subject: Optional[str], findings: tuple[RuleResult, ...]
    ) -> tuple[SuggestedAction, ...]:
        return (
            SuggestedAction(
                action_id="open_till",
                description="Open an additional staffed checkout lane.",
            ),
            SuggestedAction(
                action_id="enable_express",
                description="Consider an express lane for small baskets.",
            ),
        )


__all__ = [
    "OpenAdditionalCheckoutConfig",
    "OpenAdditionalCheckoutProvider",
    "PROVIDER_ID",
]
