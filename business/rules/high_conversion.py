"""
business/rules/high_conversion.py
----------------------------------
Unusually-high-conversion rule (``CONVERSION``).

Flags a window whose conversion rate is at or above
:attr:`~HighConversionConfig.threshold` yet still *plausible* (strictly below
:attr:`~HighConversionConfig.upper_bound`). An unusually high — but believable —
conversion is a positive operational signal (a successful promotion, a peak
hour) worth surfacing, and is deliberately kept distinct from the
``SECURITY`` suspicious-activity rule, which handles the *implausible* range
(purchases meeting or exceeding visitors).

The rule reads the conversion report's rate only — it never recomputes it.
"""

from __future__ import annotations

from dataclasses import dataclass

from business.ports.context import RuleContext
from business.ports.models import (
    AnalyticsRequirement,
    RuleCategory,
    RuleMetadata,
    RuleResult,
    Severity,
)
from business.ports.rule import Rule

RULE_ID = "high_conversion"


@dataclass(frozen=True, slots=True)
class HighConversionConfig:
    """
    Immutable configuration for :class:`HighConversionRule`.

    Attributes:
        threshold: Conversion rate (a fraction) at or above which the window is
            flagged as unusually high. Defaults to ``0.6`` (60%).
        upper_bound: Exclusive ceiling above which the window is considered
            *implausible* (handled by the suspicious-activity rule) rather than
            merely high. Defaults to ``1.0``.
        min_visitors: Minimum visitor count before the rule can fire. Defaults
            to ``5``.
        severity: The :class:`Severity` emitted findings carry. Defaults to
            :attr:`Severity.INFO`.
        enabled: Whether the rule is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``threshold`` is negative, ``upper_bound`` is not greater
            than ``threshold``, ``min_visitors`` is negative, or ``severity`` is
            not a :class:`Severity`.
    """

    threshold: float = 0.6
    upper_bound: float = 1.0
    min_visitors: int = 5
    severity: Severity = Severity.INFO
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.threshold < 0:
            raise ValueError("threshold must be non-negative")
        if not self.upper_bound > self.threshold:
            raise ValueError("upper_bound must be greater than threshold")
        if self.min_visitors < 0:
            raise ValueError("min_visitors must be non-negative")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")


class HighConversionRule(Rule):
    """Fires when a meaningful window's conversion rate is unusually (but
    plausibly) high."""

    def __init__(self, config: HighConversionConfig | None = None) -> None:
        self._config = config if config is not None else HighConversionConfig()
        self._metadata = RuleMetadata(
            rule_id=RULE_ID,
            name="Unusually high conversion",
            category=RuleCategory.CONVERSION,
            default_severity=self._config.severity,
            description=(
                "Flags windows whose conversion rate is unusually high yet "
                "still plausible (below the implausibility ceiling)."
            ),
            enabled=self._config.enabled,
            tags=("conversion",),
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def config(self) -> HighConversionConfig:
        """The (immutable) configuration this rule was built with."""
        return self._config

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset({AnalyticsRequirement.CONVERSION})

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        report = context.require_conversion()
        if report.visitors < self._config.min_visitors:
            return ()
        rate = report.conversion_rate
        if not (self._config.threshold <= rate < self._config.upper_bound):
            return ()
        message = (
            f"High conversion: {report.conversion_percentage:.1f}% "
            f"({report.purchases}/{report.visitors}) is at or above the "
            f"{self._config.threshold * 100:.1f}% threshold."
        )
        return (
            self.finding(
                context,
                message=message,
                metrics=(
                    ("visitors", float(report.visitors)),
                    ("purchases", float(report.purchases)),
                    ("conversion_rate", rate),
                    ("threshold", self._config.threshold),
                ),
            ),
        )


__all__ = ["HighConversionConfig", "HighConversionRule", "RULE_ID"]
