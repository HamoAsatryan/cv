"""
business/rules/inactive_zones.py
---------------------------------
Inactive-zones rule (``OPERATIONS``).

Flags configured zones that the store *expects* to see activity in but which
recorded fewer than :attr:`~InactiveZonesConfig.min_events` events over the
window (per the Analytics Engine's ``ZoneReport``). A silent zone can mean a
camera outage, a blocked aisle, or a mis-merchandised area — an operational
signal that a *lack* of data is itself informative.

Because the set of expected zones is store-specific, it must be configured: with
the default (empty) ``expected_zones`` the rule is inert (it produces no
findings), which is the safe, opt-in default. The rule reads the zone report's
per-zone counts only — it never recomputes them — and emits one finding per
inactive expected zone, in the configured order, so the output is deterministic.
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

RULE_ID = "inactive_zones"


@dataclass(frozen=True, slots=True)
class InactiveZonesConfig:
    """
    Immutable configuration for :class:`InactiveZonesRule`.

    Attributes:
        expected_zones: Zone identities expected to be active, in the order
            findings are emitted. Defaults to ``()`` — with no expected zones the
            rule is inert (opt-in by design).
        min_events: Minimum event count a zone must reach to be considered
            active; a zone below this (including one entirely absent from the
            report) is flagged. Defaults to ``1``.
        severity: The :class:`Severity` emitted findings carry. Defaults to
            :attr:`Severity.MEDIUM`.
        enabled: Whether the rule is active when registered. Defaults to
            ``True``.

    Raises:
        ValueError: ``expected_zones`` contains an empty value, ``min_events`` is
            not positive, or ``severity`` is not a :class:`Severity`.
    """

    expected_zones: tuple[str, ...] = ()
    min_events: int = 1
    severity: Severity = Severity.MEDIUM
    enabled: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "expected_zones", tuple(str(z) for z in self.expected_zones)
        )
        for zone in self.expected_zones:
            if not zone:
                raise ValueError("expected_zones must not contain empty values")
        if not self.min_events > 0:
            raise ValueError("min_events must be positive")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")


class InactiveZonesRule(Rule):
    """Fires per expected zone whose activity is below the minimum."""

    def __init__(self, config: InactiveZonesConfig | None = None) -> None:
        self._config = config if config is not None else InactiveZonesConfig()
        self._metadata = RuleMetadata(
            rule_id=RULE_ID,
            name="Inactive zones",
            category=RuleCategory.OPERATIONS,
            default_severity=self._config.severity,
            description=(
                "Flags configured expected zones that recorded fewer than the "
                "minimum number of events (possible outage or dead area)."
            ),
            enabled=self._config.enabled,
            tags=("operations", "zone"),
        )

    @property
    def metadata(self) -> RuleMetadata:
        return self._metadata

    @property
    def config(self) -> InactiveZonesConfig:
        """The (immutable) configuration this rule was built with."""
        return self._config

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        return frozenset({AnalyticsRequirement.ZONE})

    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        report = context.require_zones()
        findings: list[RuleResult] = []
        for zone_name in self._config.expected_zones:
            stats = report.zone(zone_name)
            event_count = 0 if stats is None else stats.event_count
            if event_count >= self._config.min_events:
                continue
            findings.append(
                self.finding(
                    context,
                    message=(
                        f"Inactive zone {zone_name!r}: {event_count} events "
                        f"is below the expected minimum of "
                        f"{self._config.min_events}."
                    ),
                    subject=zone_name,
                    metrics=(
                        ("event_count", float(event_count)),
                        ("min_events", float(self._config.min_events)),
                    ),
                )
            )
        return tuple(findings)


__all__ = ["InactiveZonesConfig", "InactiveZonesRule", "RULE_ID"]
