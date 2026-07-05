"""
business/rules/queue_congestion.py
-----------------------------------
Queue-congestion rule (``OPERATIONS``).

Flags configured queue / checkout zones that are under pressure: the number of
distinct visitors the Analytics Engine observed in the zone over the window
(``ZoneStatistics.visitor_count``), or the raw event count, has reached a
configured ceiling. This is the classic "open another till" operational signal.

The rule reads the zone report's per-zone counts only — it never recomputes
them — and emits one finding per congested queue zone, in the configured zone
order, so the output is deterministic.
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

RULE_ID = "queue_congestion"

#: Zone identities treated as queues / checkouts unless a config overrides them.
DEFAULT_QUEUE_ZONES: tuple[str, ...] = ("cashier", "checkout", "queue")


@dataclass(frozen=True, slots=True)
class QueueCongestionConfig:
    """
    Immutable configuration for :class:`QueueCongestionRule`.

    Attributes:
        queue_zones: Zone identities to monitor as queues, in the order findings
            are emitted. Defaults to :data:`DEFAULT_QUEUE_ZONES`.
        max_visitors: Distinct-visitor count at or above which a queue zone is
            flagged as congested. Defaults to ``8``.
        max_events: Optional raw event-count ceiling; when set, a queue zone
            whose ``event_count`` reaches it is flagged even if its distinct
            visitors are below ``max_visitors``. ``None`` (the default) disables
            the event-count trigger.
        severity: The :class:`Severity` emitted findings carry. Defaults to
            :attr:`Severity.HIGH`.
        enabled: Whether the rule is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``queue_zones`` contains an empty value, ``max_visitors`` is
            not positive, ``max_events`` is set but not positive, or ``severity``
            is not a :class:`Severity`.
    """

    queue_zones: tuple[str, ...] = DEFAULT_QUEUE_ZONES
    max_visitors: int = 8
    max_events: Optional[int] = None
    severity: Severity = Severity.HIGH
    enabled: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "queue_zones", tuple(str(z) for z in self.queue_zones)
        )
        for zone in self.queue_zones:
            if not zone:
                raise ValueError("queue_zones must not contain empty values")
        if not self.max_visitors > 0:
            raise ValueError("max_visitors must be positive")
        if self.max_events is not None and not self.max_events > 0:
            raise ValueError("max_events must be positive when set")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")


class QueueCongestionRule(Rule):
    """Fires per configured queue zone whose observed load reaches the ceiling."""

    def __init__(self, config: QueueCongestionConfig | None = None) -> None:
        self._config = config if config is not None else QueueCongestionConfig()
        self._metadata = RuleMetadata(
            rule_id=RULE_ID,
            name="Queue congestion",
            category=RuleCategory.OPERATIONS,
            default_severity=self._config.severity,
            description=(
                "Flags configured queue / checkout zones whose observed "
                "visitor or event load has reached the congestion ceiling."
            ),
            enabled=self._config.enabled,
            tags=("operations", "queue"),
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def config(self) -> QueueCongestionConfig:
        """The (immutable) configuration this rule was built with."""
        return self._config

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset({AnalyticsRequirement.ZONE})

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        report = context.require_zones()
        findings: list[RuleResult] = []
        for zone_name in self._config.queue_zones:
            stats = report.zone(zone_name)
            if stats is None:
                continue
            by_visitors = stats.visitor_count >= self._config.max_visitors
            by_events = (
                self._config.max_events is not None
                and stats.event_count >= self._config.max_events
            )
            if not (by_visitors or by_events):
                continue
            findings.append(
                self.finding(
                    context,
                    message=(
                        f"Queue congestion in {zone_name!r}: "
                        f"{stats.visitor_count} distinct visitors across "
                        f"{stats.event_count} events."
                    ),
                    subject=zone_name,
                    metrics=(
                        ("visitor_count", float(stats.visitor_count)),
                        ("event_count", float(stats.event_count)),
                        ("max_visitors", float(self._config.max_visitors)),
                    ),
                )
            )
        return tuple(findings)


__all__ = [
    "QueueCongestionConfig",
    "QueueCongestionRule",
    "DEFAULT_QUEUE_ZONES",
    "RULE_ID",
]
