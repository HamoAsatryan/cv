"""
business/rules/excessive_dwell_time.py
---------------------------------------
Excessive-dwell-time rule (``EXPERIENCE``).

Flags a window in which shoppers linger too long, using the dwell-time summary
the Analytics Engine computes (``DwellTimeReport``). Two independent, configurable
triggers are supported:

* the **average** dwell time reaches :attr:`~ExcessiveDwellTimeConfig.
  max_average_seconds`; and
* a chosen **tail percentile** (default P95) reaches
  :attr:`~ExcessiveDwellTimeConfig.max_percentile_seconds`.

Long dwell times can mean slow checkout, confusing layout, or under-staffing —
an experience signal worth an alert. The rule reads the report's precomputed
statistics only; it never re-derives them, and a percentile it did not receive
is simply not checked (never an error).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from analytics import DwellTimeReport

from business.ports.context import RuleContext
from business.ports.models import (
    AnalyticsRequirement,
    RuleCategory,
    RuleMetadata,
    RuleResult,
    Severity,
)
from business.ports.rule import Rule

RULE_ID = "excessive_dwell_time"


@dataclass(frozen=True, slots=True)
class ExcessiveDwellTimeConfig:
    """
    Immutable configuration for :class:`ExcessiveDwellTimeRule`.

    Attributes:
        max_average_seconds: Average dwell time (seconds) at or above which a
            finding is emitted. Defaults to ``300`` (5 minutes).
        percentile: The tail percentile checked against
            ``max_percentile_seconds``. Defaults to ``95.0``.
        max_percentile_seconds: The ceiling (seconds) for the chosen percentile.
            ``None`` (the default) disables the percentile trigger, leaving only
            the average trigger active.
        min_samples: Minimum dwell-time sample count before the rule can fire.
            Defaults to ``1``.
        severity: The :class:`Severity` emitted findings carry. Defaults to
            :attr:`Severity.MEDIUM`.
        enabled: Whether the rule is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``max_average_seconds`` is negative, ``percentile`` is
            outside ``[0, 100]``, ``max_percentile_seconds`` is set but negative,
            ``min_samples`` is negative, or ``severity`` is not a
            :class:`Severity`.
    """

    max_average_seconds: float = 300.0
    percentile: float = 95.0
    max_percentile_seconds: Optional[float] = None
    min_samples: int = 1
    severity: Severity = Severity.MEDIUM
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.max_average_seconds < 0:
            raise ValueError("max_average_seconds must be non-negative")
        if not (0.0 <= self.percentile <= 100.0):
            raise ValueError("percentile must be within [0, 100]")
        if (
            self.max_percentile_seconds is not None
            and self.max_percentile_seconds < 0
        ):
            raise ValueError("max_percentile_seconds must be non-negative")
        if self.min_samples < 0:
            raise ValueError("min_samples must be non-negative")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")


class ExcessiveDwellTimeRule(Rule):
    """Fires when average and/or tail-percentile dwell time is excessive."""

    def __init__(
        self, config: ExcessiveDwellTimeConfig | None = None
    ) -> None:
        self._config = (
            config if config is not None else ExcessiveDwellTimeConfig()
        )
        self._metadata = RuleMetadata(
            rule_id=RULE_ID,
            name="Excessive dwell time",
            category=RuleCategory.EXPERIENCE,
            default_severity=self._config.severity,
            description=(
                "Flags windows where average or tail-percentile dwell time "
                "reaches the configured ceilings."
            ),
            enabled=self._config.enabled,
            tags=("experience", "dwell_time"),
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def config(self) -> ExcessiveDwellTimeConfig:
        """The (immutable) configuration this rule was built with."""
        return self._config

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset({AnalyticsRequirement.DWELL_TIME})

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        report = context.require_dwell()
        if report.sample_count < self._config.min_samples:
            return ()

        findings: list[RuleResult] = []
        if report.average_seconds >= self._config.max_average_seconds:
            findings.append(
                self.finding(
                    context,
                    message=(
                        f"Excessive average dwell time: "
                        f"{report.average_seconds:.1f}s across "
                        f"{report.sample_count} samples is at or above the "
                        f"{self._config.max_average_seconds:.1f}s threshold."
                    ),
                    metrics=(
                        ("average_seconds", report.average_seconds),
                        ("sample_count", float(report.sample_count)),
                        (
                            "max_average_seconds",
                            self._config.max_average_seconds,
                        ),
                    ),
                )
            )

        percentile_finding = self._percentile_finding(context, report)
        if percentile_finding is not None:
            findings.append(percentile_finding)
        return tuple(findings)

    def _percentile_finding(
        self, context: RuleContext, report: DwellTimeReport
    ) -> Optional[RuleResult]:
        ceiling = self._config.max_percentile_seconds
        if ceiling is None:
            return None
        # The percentile may not have been computed (the caller chose different
        # percentiles), in which case the percentile trigger is silently skipped
        # rather than raising.
        try:
            value = report.percentile(self._config.percentile)
        except KeyError:
            return None
        if value < ceiling:
            return None
        return self.finding(
            context,
            message=(
                f"Excessive dwell time at P{self._config.percentile:g}: "
                f"{value:.1f}s is at or above the {ceiling:.1f}s threshold."
            ),
            metrics=(
                ("percentile", self._config.percentile),
                ("percentile_seconds", float(value)),
                ("max_percentile_seconds", float(ceiling)),
            ),
        )


__all__ = ["ExcessiveDwellTimeConfig", "ExcessiveDwellTimeRule", "RULE_ID"]
