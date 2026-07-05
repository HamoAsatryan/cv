"""
recommendation/config.py
-------------------------
The Recommendation Engine's immutable engine configuration.

:class:`RecommendationEngineConfig` is a frozen value object bundling the
per-provider configuration for every built-in recommendation provider plus any
number of configurable threshold-driven recommendations. It is what a
composition root passes to
:func:`recommendation.factory.build_recommendation_engine` to obtain a
fully-wired engine with sensible defaults, while still being able to tune any
individual provider's priority / confidence / severity / enabled flag or add
custom threshold recommendations.

It references only the per-provider config objects (which in turn reference only
the recommendation value objects and the Business Logic ``Severity``); it carries
no storage, query, analytics, dashboard, or backend concern.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from recommendation.recommendations import (
    ImproveConversionConfig,
    IncreaseStaffingConfig,
    InvestigateSuspiciousActivityConfig,
    MonitorHighConversionConfig,
    OpenAdditionalCheckoutConfig,
    OptimizeInactiveZonesConfig,
    ReduceExcessiveDwellTimeConfig,
    ThresholdRecommendationConfig,
)


@dataclass(frozen=True, slots=True)
class RecommendationEngineConfig:
    """
    Immutable configuration for the built-in recommendation engine.

    Each field is the immutable config for one built-in provider (defaults
    produce a sensible out-of-the-box recommendation set); ``threshold_recommendations``
    adds any number of configurable, threshold-driven recommendations.

    Attributes:
        investigate_suspicious_activity: Config for the suspicious-activity
            provider.
        open_additional_checkout: Config for the open-checkout provider.
        increase_staffing: Config for the increase-staffing provider.
        improve_conversion: Config for the improve-conversion provider.
        reduce_excessive_dwell_time: Config for the reduce-dwell-time provider.
        optimize_inactive_zones: Config for the optimize-inactive-zones provider.
        monitor_high_conversion: Config for the monitor-high-conversion provider.
        threshold_recommendations: Zero or more configurable threshold-driven
            recommendation configs; each must carry a distinct
            ``recommendation_id``.

    Raises:
        ValueError: ``threshold_recommendations`` contains a duplicate
            ``recommendation_id``.
    """

    investigate_suspicious_activity: InvestigateSuspiciousActivityConfig = field(
        default_factory=InvestigateSuspiciousActivityConfig
    )
    open_additional_checkout: OpenAdditionalCheckoutConfig = field(
        default_factory=OpenAdditionalCheckoutConfig
    )
    increase_staffing: IncreaseStaffingConfig = field(
        default_factory=IncreaseStaffingConfig
    )
    improve_conversion: ImproveConversionConfig = field(
        default_factory=ImproveConversionConfig
    )
    reduce_excessive_dwell_time: ReduceExcessiveDwellTimeConfig = field(
        default_factory=ReduceExcessiveDwellTimeConfig
    )
    optimize_inactive_zones: OptimizeInactiveZonesConfig = field(
        default_factory=OptimizeInactiveZonesConfig
    )
    monitor_high_conversion: MonitorHighConversionConfig = field(
        default_factory=MonitorHighConversionConfig
    )
    threshold_recommendations: tuple[ThresholdRecommendationConfig, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "threshold_recommendations",
            tuple(self.threshold_recommendations),
        )
        seen: set[str] = set()
        for recommendation in self.threshold_recommendations:
            if recommendation.recommendation_id in seen:
                raise ValueError(
                    "duplicate threshold recommendation_id: "
                    f"{recommendation.recommendation_id!r}"
                )
            seen.add(recommendation.recommendation_id)


__all__ = ["RecommendationEngineConfig"]
