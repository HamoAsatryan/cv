"""
business/rules/zone_overload.py
--------------------------------
Zone-overload rule (``CAPACITY``).

Flags any zone that is absorbing a disproportionate share of activity, using the
per-zone utilization the Analytics Engine computes (``ZoneStatistics.
utilization`` — a zone's fraction of all zoned events). A zone at or above
:attr:`~ZoneOverloadConfig.max_utilization` is a capacity hot-spot (crowding,
bottleneck) worth an operational alert; an optional absolute event-count ceiling
covers the case where a single busy zone should be flagged regardless of its
relative share.

The rule reads the zone report's precomputed utilization and counts only — it
never re-derives them — and emits one finding per overloaded zone in the
report's canonical (name-sorted) order, so the output is deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass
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

RULE_ID = "zone_overload"


@dataclass(frozen=True, slots=True)
class ZoneOverloadConfig:
    """
    Immutable configuration for :class:`ZoneOverloadRule`.

    Attributes:
        max_utilization: Utilization share (a fraction in ``[0, 1]``) at or above
            which a zone is flagged as overloaded. Defaults to ``0.5`` (one zone
            absorbing at least half of all zoned activity).
        max_events: Optional absolute event-count ceiling; when set, a zone whose
            ``event_count`` reaches it is flagged even if its utilization is
            below ``max_utilization``. ``None`` (the default) disables the
            event-count trigger.
        min_zoned_events: Minimum total zoned events in the window before the
            rule can fire, so a share computed from a handful of events is not
            treated as significant. Defaults to ``1``.
        severity: The :class:`Severity` emitted findings carry. Defaults to
            :attr:`Severity.HIGH`.
        enabled: Whether the rule is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``max_utilization`` is outside ``[0, 1]``, ``max_events`` is
            set but not positive, ``min_zoned_events`` is negative, or
            ``severity`` is not a :class:`Severity`.
    """

    max_utilization: float = 0.5
    max_events: Optional[int] = None
    min_zoned_events: int = 1
    severity: Severity = Severity.HIGH
    enabled: bool = True

    def __post_init__(self) -> None:
        if not (0.0 <= self.max_utilization <= 1.0):
            raise ValueError("max_utilization must be within [0, 1]")
        if self.max_events is not None and not self.max_events > 0:
            raise ValueError("max_events must be positive when set")
        if self.min_zoned_events < 0:
            raise ValueError("min_zoned_events must be non-negative")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")


class ZoneOverloadRule(Rule):
    """Fires per zone whose utilization or event count reaches the ceiling."""

    def __init__(self, config: ZoneOverloadConfig | None = None) -> None:
        self._config = config if config is not None else ZoneOverloadConfig()
        self._metadata = RuleMetadata(
            rule_id=RULE_ID,
            name="Zone overload",
            category=RuleCategory.CAPACITY,
            default_severity=self._config.severity,
            description=(
                "Flags zones whose share of activity (utilization) or absolute "
                "event count reaches the configured overload ceiling."
            ),
            enabled=self._config.enabled,
            tags=("capacity", "zone"),
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def config(self) -> ZoneOverloadConfig:
        """The (immutable) configuration this rule was built with."""
        return self._config

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset({AnalyticsRequirement.ZONE})

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        report = context.require_zones()
        if report.zoned_events < self._config.min_zoned_events:
            return ()

        findings: list[RuleResult] = []
        for stats in report.zones:
            by_utilization = stats.utilization >= self._config.max_utilization
            by_events = (
                self._config.max_events is not None
                and stats.event_count >= self._config.max_events
            )
            if not (by_utilization or by_events):
                continue
            findings.append(
                self.finding(
                    context,
                    message=(
                        f"Zone overload in {stats.zone!r}: "
                        f"{stats.utilization_percentage:.1f}% of zoned activity "
                        f"across {stats.event_count} events."
                    ),
                    subject=stats.zone,
                    metrics=(
                        ("event_count", float(stats.event_count)),
                        ("visitor_count", float(stats.visitor_count)),
                        ("utilization", stats.utilization),
                        ("max_utilization", self._config.max_utilization),
                    ),
                )
            )
        return tuple(findings)


__all__ = ["ZoneOverloadConfig", "ZoneOverloadRule", "RULE_ID"]
