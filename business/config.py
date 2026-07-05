"""
business/config.py
-------------------
The Business Logic Layer's immutable engine configuration.

:class:`RuleEngineConfig` is a backend-neutral, frozen value object bundling the
per-rule configuration for every built-in rule plus the engine-level behaviour
(whether to degrade gracefully when an analytics read fails). It is what a
composition root passes to :func:`business.factory.build_rule_engine` to obtain
a fully-wired engine with sensible defaults, while still being able to tune any
individual rule or add configurable threshold alerts.

It references only the per-rule config objects (which in turn reference only the
business value objects and analytics abstractions); it carries no storage,
query, dashboard, or backend concern.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from business.rules import (
    ExcessiveDwellTimeConfig,
    HighConversionConfig,
    InactiveZonesConfig,
    LowConversionConfig,
    QueueCongestionConfig,
    SuspiciousActivityConfig,
    ThresholdAlertConfig,
    ZoneOverloadConfig,
)


@dataclass(frozen=True, slots=True)
class RuleEngineConfig:
    """
    Immutable, backend-neutral configuration for the built-in rule engine.

    Each field is the immutable config for one built-in rule (defaults produce
    a sensible out-of-the-box rule set); ``threshold_alerts`` adds any number of
    configurable metric/threshold alerts.

    Attributes:
        suspicious_activity: Config for the suspicious-activity rule.
        low_conversion: Config for the low-conversion rule.
        high_conversion: Config for the high-conversion rule.
        queue_congestion: Config for the queue-congestion rule.
        excessive_dwell_time: Config for the excessive-dwell-time rule.
        zone_overload: Config for the zone-overload rule.
        inactive_zones: Config for the inactive-zones rule.
        threshold_alerts: Zero or more configurable threshold-alert configs; each
            must carry a distinct ``alert_id``.
        tolerate_partial_failures: When ``True`` (the default), an analytics read
            that fails skips the rules that needed it rather than aborting the
            whole evaluation (a resilient engine where one broken metric never
            blanks the others). When ``False``, the first analytics failure is
            raised as a :class:`~business.ports.errors.RuleEvaluationError`.

    Raises:
        ValueError: ``threshold_alerts`` contains a duplicate ``alert_id``.
    """

    suspicious_activity: SuspiciousActivityConfig = field(
        default_factory=SuspiciousActivityConfig
    )
    low_conversion: LowConversionConfig = field(
        default_factory=LowConversionConfig
    )
    high_conversion: HighConversionConfig = field(
        default_factory=HighConversionConfig
    )
    queue_congestion: QueueCongestionConfig = field(
        default_factory=QueueCongestionConfig
    )
    excessive_dwell_time: ExcessiveDwellTimeConfig = field(
        default_factory=ExcessiveDwellTimeConfig
    )
    zone_overload: ZoneOverloadConfig = field(default_factory=ZoneOverloadConfig)
    inactive_zones: InactiveZonesConfig = field(
        default_factory=InactiveZonesConfig
    )
    threshold_alerts: tuple[ThresholdAlertConfig, ...] = ()
    tolerate_partial_failures: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "threshold_alerts", tuple(self.threshold_alerts)
        )
        seen: set[str] = set()
        for alert in self.threshold_alerts:
            if alert.alert_id in seen:
                raise ValueError(
                    f"duplicate threshold alert_id: {alert.alert_id!r}"
                )
            seen.add(alert.alert_id)


__all__ = ["RuleEngineConfig"]
