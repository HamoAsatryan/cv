"""
business/ports/context.py
--------------------------
The :class:`RuleContext` — the immutable bundle of Analytics Engine outputs a
rule evaluates against.

A context is the *only* thing a rule sees. It carries the analytics reports
(``ConversionReport``, ``DwellTimeReport``, ``ZoneReport``, and an optional live
``RealtimeSnapshot``) that the engine gathered for the current
:class:`AnalyticsWindow`, plus the evaluation timestamp. Because the reports are
themselves immutable analytics value objects and the context is a frozen
dataclass, a rule *cannot* mutate analytics state through it — rule evaluation
is read-only by construction (a hard requirement of Milestone 5).

The context references only analytics abstractions; it never sees an
``EventRepository``, a storage backend, or SQL. The engine populates it by
reusing the Analytics Engine's calculations verbatim — the Business Logic Layer
computes no analytics of its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from analytics import (
    AnalyticsWindow,
    ConversionReport,
    DwellTimeReport,
    RealtimeSnapshot,
    ZoneReport,
)

from business.ports.errors import RuleEvaluationError
from business.ports.models import AnalyticsRequirement


@dataclass(frozen=True, slots=True)
class RuleContext:
    """
    Immutable snapshot of the analytics a rule evaluates against.

    Every present report was computed over :attr:`window`, so a rule can freely
    combine them without worrying about mixing windows. A report is ``None``
    when the engine did not gather it (no rule required it) or could not gather
    it (its analytics collaborator was unavailable); in the latter case the
    engine skips any rule that required it, so a rule that declares a
    requirement can safely call the matching ``require_*`` accessor.

    Attributes:
        window: The :class:`AnalyticsWindow` every report was computed over.
        evaluated_at: Timezone-aware UTC instant the context was assembled;
            rules stamp their findings with it so a whole pass agrees.
        conversion: Reused :class:`ConversionReport`, or ``None``.
        dwell: Reused :class:`DwellTimeReport`, or ``None``.
        zones: Reused :class:`ZoneReport`, or ``None``.
        realtime: Reused live :class:`RealtimeSnapshot`, or ``None``.

    Raises:
        ValueError: ``evaluated_at`` is not timezone-aware, ``window`` is not an
            ``AnalyticsWindow``, or a present report's window disagrees with
            ``window`` (the context would be internally inconsistent).
    """

    window: AnalyticsWindow
    evaluated_at: datetime
    conversion: Optional[ConversionReport] = None
    dwell: Optional[DwellTimeReport] = None
    zones: Optional[ZoneReport] = None
    realtime: Optional[RealtimeSnapshot] = None

    def __post_init__(self) -> None:
        if self.evaluated_at.tzinfo is None:
            raise ValueError("evaluated_at must be timezone-aware")
        if not isinstance(self.window, AnalyticsWindow):
            raise ValueError("window must be an AnalyticsWindow")
        for name, report in (
            ("conversion", self.conversion),
            ("dwell", self.dwell),
            ("zones", self.zones),
            ("realtime", self.realtime),
        ):
            if report is not None and report.window != self.window:
                raise ValueError(
                    f"{name} report window must match the context window"
                )

    # ── Availability ─────────────────────────────────────────────────────
    def has(self, requirement: AnalyticsRequirement) -> bool:
        """Whether the report for ``requirement`` was gathered into this context."""
        return self._report_for(requirement) is not None

    def available(self) -> frozenset[AnalyticsRequirement]:
        """The set of analytics requirements this context can satisfy."""
        return frozenset(
            requirement
            for requirement in AnalyticsRequirement
            if self.has(requirement)
        )

    def satisfies(
        self, requirements: frozenset[AnalyticsRequirement]
    ) -> bool:
        """Whether every requirement in ``requirements`` is available."""
        return requirements.issubset(self.available())

    def _report_for(
        self, requirement: AnalyticsRequirement
    ) -> Optional[object]:
        if requirement is AnalyticsRequirement.CONVERSION:
            return self.conversion
        if requirement is AnalyticsRequirement.DWELL_TIME:
            return self.dwell
        if requirement is AnalyticsRequirement.ZONE:
            return self.zones
        return self.realtime

    # ── Typed, non-optional accessors ──────────────────────────────────────
    def require_conversion(self) -> ConversionReport:
        """Return the conversion report, or raise if it was not gathered."""
        if self.conversion is None:
            raise RuleEvaluationError(
                "conversion report is required but was not gathered"
            )
        return self.conversion

    def require_dwell(self) -> DwellTimeReport:
        """Return the dwell-time report, or raise if it was not gathered."""
        if self.dwell is None:
            raise RuleEvaluationError(
                "dwell-time report is required but was not gathered"
            )
        return self.dwell

    def require_zones(self) -> ZoneReport:
        """Return the zone report, or raise if it was not gathered."""
        if self.zones is None:
            raise RuleEvaluationError(
                "zone report is required but was not gathered"
            )
        return self.zones

    def require_realtime(self) -> RealtimeSnapshot:
        """Return the realtime snapshot, or raise if it was not gathered."""
        if self.realtime is None:
            raise RuleEvaluationError(
                "realtime snapshot is required but was not gathered"
            )
        return self.realtime


__all__ = ["RuleContext"]
