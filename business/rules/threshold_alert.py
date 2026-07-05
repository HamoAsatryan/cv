"""
business/rules/threshold_alert.py
----------------------------------
Configurable threshold-alert rule (``CUSTOM`` by default).

A single, general-purpose rule that fires when a selected analytics *metric*
crosses a configured *threshold* under a configured *comparison* operator. It
lets an operator define ad-hoc alerts ("tell me when the conversion rate drops
below 3%", "when average dwell exceeds 400s", "when zoned events exceed 1000")
without writing a new rule class — the Open/Closed extension point for the
common "watch a number" case.

The rule reads a single scalar out of the Analytics Engine's reports (never
recomputing it) via a well-defined :class:`Metric` selector, so it depends only
on analytics abstractions and stays fully typed and testable. Multiple threshold
alerts coexist because each carries a distinct ``alert_id`` that namespaces its
``rule_id``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from business.ports.context import RuleContext
from business.ports.models import (
    AnalyticsRequirement,
    RuleCategory,
    RuleMetadata,
    RuleResult,
    Severity,
)
from business.ports.rule import Rule

RULE_ID_PREFIX = "threshold_alert"


class Metric(Enum):
    """A scalar analytics metric a threshold alert can watch."""

    CONVERSION_RATE = "conversion_rate"
    VISITORS = "visitors"
    PURCHASES = "purchases"
    EXITS = "exits"
    DWELL_AVERAGE_SECONDS = "dwell_average_seconds"
    DWELL_MEDIAN_SECONDS = "dwell_median_seconds"
    DWELL_MAX_SECONDS = "dwell_max_seconds"
    DWELL_SAMPLE_COUNT = "dwell_sample_count"
    ZONED_EVENTS = "zoned_events"
    ZONE_COUNT = "zone_count"
    EVENTS_PER_SECOND = "events_per_second"
    PROCESSED_EVENTS = "processed_events"

    @property
    def requirement(self) -> AnalyticsRequirement:
        """The analytics report this metric is read from."""
        return _METRIC_REQUIREMENT[self]

    @property
    def label(self) -> str:
        """A human-readable label for messages."""
        return _METRIC_LABEL[self]


_METRIC_REQUIREMENT: dict[Metric, AnalyticsRequirement] = {
    Metric.CONVERSION_RATE: AnalyticsRequirement.CONVERSION,
    Metric.VISITORS: AnalyticsRequirement.CONVERSION,
    Metric.PURCHASES: AnalyticsRequirement.CONVERSION,
    Metric.EXITS: AnalyticsRequirement.CONVERSION,
    Metric.DWELL_AVERAGE_SECONDS: AnalyticsRequirement.DWELL_TIME,
    Metric.DWELL_MEDIAN_SECONDS: AnalyticsRequirement.DWELL_TIME,
    Metric.DWELL_MAX_SECONDS: AnalyticsRequirement.DWELL_TIME,
    Metric.DWELL_SAMPLE_COUNT: AnalyticsRequirement.DWELL_TIME,
    Metric.ZONED_EVENTS: AnalyticsRequirement.ZONE,
    Metric.ZONE_COUNT: AnalyticsRequirement.ZONE,
    Metric.EVENTS_PER_SECOND: AnalyticsRequirement.REALTIME,
    Metric.PROCESSED_EVENTS: AnalyticsRequirement.REALTIME,
}

_METRIC_LABEL: dict[Metric, str] = {
    Metric.CONVERSION_RATE: "conversion rate",
    Metric.VISITORS: "visitors",
    Metric.PURCHASES: "purchases",
    Metric.EXITS: "exits",
    Metric.DWELL_AVERAGE_SECONDS: "average dwell seconds",
    Metric.DWELL_MEDIAN_SECONDS: "median dwell seconds",
    Metric.DWELL_MAX_SECONDS: "maximum dwell seconds",
    Metric.DWELL_SAMPLE_COUNT: "dwell samples",
    Metric.ZONED_EVENTS: "zoned events",
    Metric.ZONE_COUNT: "zone count",
    Metric.EVENTS_PER_SECOND: "events per second",
    Metric.PROCESSED_EVENTS: "processed events",
}


def _extract(metric: Metric, context: RuleContext) -> float:
    """Read ``metric``'s scalar value out of the (guaranteed-present) report."""
    if metric.requirement is AnalyticsRequirement.CONVERSION:
        conversion = context.require_conversion()
        if metric is Metric.CONVERSION_RATE:
            return conversion.conversion_rate
        if metric is Metric.VISITORS:
            return float(conversion.visitors)
        if metric is Metric.PURCHASES:
            return float(conversion.purchases)
        return float(conversion.exits)
    if metric.requirement is AnalyticsRequirement.DWELL_TIME:
        dwell = context.require_dwell()
        if metric is Metric.DWELL_AVERAGE_SECONDS:
            return dwell.average_seconds
        if metric is Metric.DWELL_MEDIAN_SECONDS:
            return dwell.median_seconds
        if metric is Metric.DWELL_MAX_SECONDS:
            return dwell.maximum_seconds
        return float(dwell.sample_count)
    if metric.requirement is AnalyticsRequirement.ZONE:
        zones = context.require_zones()
        if metric is Metric.ZONED_EVENTS:
            return float(zones.zoned_events)
        return float(len(zones.zones))
    realtime = context.require_realtime()
    if metric is Metric.EVENTS_PER_SECOND:
        return realtime.events_per_second
    return float(realtime.processed_events)


class Comparison(Enum):
    """A comparison operator for a threshold alert."""

    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    EQ = "eq"
    NE = "ne"

    @property
    def symbol(self) -> str:
        """A human-readable symbol for messages."""
        return _COMPARISON_SYMBOL[self]

    def compare(self, value: float, threshold: float) -> bool:
        """Whether ``value`` satisfies this comparison against ``threshold``."""
        if self is Comparison.GT:
            return value > threshold
        if self is Comparison.GTE:
            return value >= threshold
        if self is Comparison.LT:
            return value < threshold
        if self is Comparison.LTE:
            return value <= threshold
        if self is Comparison.EQ:
            return math.isclose(value, threshold)
        return not math.isclose(value, threshold)


_COMPARISON_SYMBOL: dict[Comparison, str] = {
    Comparison.GT: ">",
    Comparison.GTE: ">=",
    Comparison.LT: "<",
    Comparison.LTE: "<=",
    Comparison.EQ: "==",
    Comparison.NE: "!=",
}


@dataclass(frozen=True, slots=True)
class ThresholdAlertConfig:
    """
    Immutable configuration for one :class:`ThresholdAlertRule`.

    Attributes:
        alert_id: A stable, non-empty identifier unique among the configured
            threshold alerts; it namespaces the rule's ``rule_id`` as
            ``"threshold_alert:<alert_id>"`` so several alerts coexist.
        metric: The :class:`Metric` to watch.
        comparison: The :class:`Comparison` operator applied to the metric.
        threshold: The threshold the metric is compared against; must be finite.
        severity: The :class:`Severity` emitted findings carry. Defaults to
            :attr:`Severity.MEDIUM`.
        category: The :class:`RuleCategory` of emitted findings. Defaults to
            :attr:`RuleCategory.CUSTOM`.
        message: An optional custom message; when ``None`` a descriptive default
            is generated from the metric, operator, threshold, and actual value.
        enabled: Whether the rule is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``alert_id`` is empty, ``threshold`` is not finite, or a
            typed field is the wrong type.
    """

    alert_id: str
    metric: Metric
    comparison: Comparison
    threshold: float
    severity: Severity = Severity.MEDIUM
    category: RuleCategory = RuleCategory.CUSTOM
    message: Optional[str] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if not self.alert_id:
            raise ValueError("alert_id must be a non-empty string")
        if not isinstance(self.metric, Metric):
            raise ValueError("metric must be a Metric")
        if not isinstance(self.comparison, Comparison):
            raise ValueError("comparison must be a Comparison")
        object.__setattr__(self, "threshold", float(self.threshold))
        if not math.isfinite(self.threshold):
            raise ValueError("threshold must be finite")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")
        if not isinstance(self.category, RuleCategory):
            raise ValueError("category must be a RuleCategory")


class ThresholdAlertRule(Rule):
    """Fires when a configured analytics metric crosses a configured threshold."""

    def __init__(self, config: ThresholdAlertConfig) -> None:
        if not isinstance(config, ThresholdAlertConfig):
            raise ValueError("config must be a ThresholdAlertConfig")
        self._config = config
        self._metadata = RuleMetadata(
            rule_id=f"{RULE_ID_PREFIX}:{config.alert_id}",
            name=f"Threshold alert: {config.alert_id}",
            category=config.category,
            default_severity=config.severity,
            description=(
                f"Fires when {config.metric.label} {config.comparison.symbol} "
                f"{config.threshold:g}."
            ),
            enabled=config.enabled,
            tags=("custom", "threshold"),
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def config(self) -> ThresholdAlertConfig:
        """The (immutable) configuration this rule was built with."""
        return self._config

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset({self._config.metric.requirement})

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        value = _extract(self._config.metric, context)
        if not self._config.comparison.compare(value, self._config.threshold):
            return ()
        message = self._config.message
        if message is None:
            message = (
                f"Threshold alert {self._config.alert_id!r}: "
                f"{self._config.metric.label} = {value:g} "
                f"{self._config.comparison.symbol} {self._config.threshold:g}."
            )
        return (
            self.finding(
                context,
                message=message,
                subject=self._config.metric.value,
                metrics=(
                    (self._config.metric.value, value),
                    ("threshold", self._config.threshold),
                ),
            ),
        )


__all__ = [
    "Metric",
    "Comparison",
    "ThresholdAlertConfig",
    "ThresholdAlertRule",
    "RULE_ID_PREFIX",
]
