"""
business/rules/low_conversion.py
---------------------------------
Unusually-low-conversion rule (``CONVERSION``).

Flags a window whose conversion rate (``purchases / visitors``, computed by the
Analytics Engine) is at or below :attr:`~LowConversionConfig.threshold` while
the visitor sample is large enough to be meaningful. A persistently low
conversion is the canonical retail signal that something is wrong with the
store experience (staffing, layout, pricing) and is worth an operational alert.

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

RULE_ID = "low_conversion"


@dataclass(frozen=True, slots=True)
class LowConversionConfig:
    """
    Immutable configuration for :class:`LowConversionRule`.

    Attributes:
        threshold: Conversion rate (a fraction in ``[0, 1]``) at or below which
            the window is flagged. Defaults to ``0.05`` (5%).
        min_visitors: Minimum visitor count before the rule can fire, so a small
            sample's low rate is not treated as significant. Defaults to ``5``.
        severity: The :class:`Severity` emitted findings carry. Defaults to
            :attr:`Severity.MEDIUM`.
        enabled: Whether the rule is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``threshold`` is outside ``[0, 1]``, ``min_visitors`` is
            negative, or ``severity`` is not a :class:`Severity`.
    """

    threshold: float = 0.05
    min_visitors: int = 5
    severity: Severity = Severity.MEDIUM
    enabled: bool = True

    def __post_init__(self) -> None:
        if not (0.0 <= self.threshold <= 1.0):
            raise ValueError("threshold must be within [0, 1]")
        if self.min_visitors < 0:
            raise ValueError("min_visitors must be non-negative")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")


class LowConversionRule(Rule):
    """Fires when a meaningful window's conversion rate is unusually low."""

    def __init__(self, config: LowConversionConfig | None = None) -> None:
        self._config = config if config is not None else LowConversionConfig()
        self._metadata = RuleMetadata(
            rule_id=RULE_ID,
            name="Unusually low conversion",
            category=RuleCategory.CONVERSION,
            default_severity=self._config.severity,
            description=(
                "Flags windows whose conversion rate is at or below the "
                "configured low-water mark on a large-enough visitor sample."
            ),
            enabled=self._config.enabled,
            tags=("conversion",),
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def config(self) -> LowConversionConfig:
        """The (immutable) configuration this rule was built with."""
        return self._config

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset({AnalyticsRequirement.CONVERSION})

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        report = context.require_conversion()
        if report.visitors < self._config.min_visitors:
            return ()
        if report.conversion_rate > self._config.threshold:
            return ()
        message = (
            f"Low conversion: {report.conversion_percentage:.1f}% "
            f"({report.purchases}/{report.visitors}) is at or below the "
            f"{self._config.threshold * 100:.1f}% threshold."
        )
        return (
            self.finding(
                context,
                message=message,
                metrics=(
                    ("visitors", float(report.visitors)),
                    ("purchases", float(report.purchases)),
                    ("conversion_rate", report.conversion_rate),
                    ("threshold", self._config.threshold),
                ),
            ),
        )


__all__ = ["LowConversionConfig", "LowConversionRule", "RULE_ID"]
