"""
business/rules/suspicious_activity.py
--------------------------------------
Suspicious-activity detection rule (``SECURITY``).

Flags a window in which the recorded activity is implausible in a way that
suggests theft, fraud, or a data-integrity problem: **more purchases than
recorded visitors**. The Analytics Engine already computes the conversion rate
(``purchases / visitors``); a value at or above :attr:`~SuspiciousActivityConfig.
suspicious_conversion_ratio` (``1.0`` by default) means at least as many
purchases were seen as people who entered, which should not happen in a
correctly instrumented store and is worth surfacing to a security desk.

The degenerate case of **purchases recorded with zero visitors** is treated as
suspicious unconditionally: the conversion rate is defined as ``0.0`` when there
are no visitors, so the ratio test alone can never catch it, yet a purchase with
no recorded entry is a categorical anomaly regardless of sample size.

The rule reads the conversion report's values only — it never recomputes the
rate — so it stays a thin, testable policy over the analytics output.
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

RULE_ID = "suspicious_activity"


@dataclass(frozen=True, slots=True)
class SuspiciousActivityConfig:
    """
    Immutable configuration for :class:`SuspiciousActivityRule`.

    Attributes:
        min_visitors: Minimum visitor count before the *ratio-based* detection
            can fire, so small-sample noise is not flagged. Defaults to ``1``.
            This gate does not apply to the zero-visitor-with-purchases anomaly,
            which is always flagged.
        suspicious_conversion_ratio: Conversion rate (``purchases / visitors``)
            at or above which the activity is flagged as suspicious. ``1.0``
            (the default) means "purchases meet or exceed entries".
        severity: The :class:`Severity` emitted findings carry. Defaults to
            :attr:`Severity.CRITICAL`.
        enabled: Whether the rule is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``min_visitors`` is negative, ``suspicious_conversion_ratio``
            is not positive, or ``severity`` is not a :class:`Severity`.
    """

    min_visitors: int = 1
    suspicious_conversion_ratio: float = 1.0
    severity: Severity = Severity.CRITICAL
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.min_visitors < 0:
            raise ValueError("min_visitors must be non-negative")
        if not self.suspicious_conversion_ratio > 0:
            raise ValueError("suspicious_conversion_ratio must be positive")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")


class SuspiciousActivityRule(Rule):
    """Fires when purchases implausibly meet or exceed recorded visitors."""

    def __init__(
        self, config: SuspiciousActivityConfig | None = None
    ) -> None:
        self._config = config if config is not None else SuspiciousActivityConfig()
        self._metadata = RuleMetadata(
            rule_id=RULE_ID,
            name="Suspicious activity",
            category=RuleCategory.SECURITY,
            default_severity=self._config.severity,
            description=(
                "Flags windows where purchases meet or exceed recorded "
                "visitors, indicating possible theft, fraud, or missing entry "
                "detections."
            ),
            enabled=self._config.enabled,
            tags=("security", "anomaly"),
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def config(self) -> SuspiciousActivityConfig:
        """The (immutable) configuration this rule was built with."""
        return self._config

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset({AnalyticsRequirement.CONVERSION})

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        report = context.require_conversion()
        # Degenerate anomaly: purchases recorded with zero visitors. The
        # conversion rate is *defined* as 0.0 when there are no visitors
        # (ConversionReport), so the ratio test below can never catch this
        # case, and the ``min_visitors`` gate would always exclude it. Yet a
        # purchase with no recorded entry is a categorical data-integrity /
        # theft signal, independent of sample size, so it is flagged
        # unconditionally.
        zero_visitor_purchases = report.visitors == 0 and report.purchases > 0
        if not zero_visitor_purchases:
            if report.visitors < self._config.min_visitors:
                return ()
            if report.conversion_rate < self._config.suspicious_conversion_ratio:
                return ()
        if zero_visitor_purchases:
            message = (
                f"Suspicious activity: {report.purchases} purchases recorded "
                "against 0 visitors; possible theft, fraud, or missing entry "
                "detections."
            )
        else:
            message = (
                f"Suspicious activity: {report.purchases} purchases against "
                f"{report.visitors} visitors "
                f"({report.conversion_percentage:.1f}% conversion) meets or "
                "exceeds the plausible ceiling; possible theft, fraud, or "
                "missing entry detections."
            )
        return (
            self.finding(
                context,
                message=message,
                metrics=(
                    ("visitors", float(report.visitors)),
                    ("purchases", float(report.purchases)),
                    ("exits", float(report.exits)),
                    ("conversion_rate", report.conversion_rate),
                ),
            ),
        )


__all__ = ["SuspiciousActivityConfig", "SuspiciousActivityRule", "RULE_ID"]
