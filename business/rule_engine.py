"""
business/rule_engine.py
------------------------
The concrete Business Logic engine: a read-only evaluator that runs pluggable
business rules over the Analytics Engine's outputs and returns immutable
findings.

``BusinessRuleEngine`` implements the ``RuleEngine`` port. Its guiding principle
is **reuse, not duplication** (PLATFORM_ARCHITECTURE §1.5): it computes no metric
itself. Instead it holds the analytics *abstractions* — a ``ConversionAnalytics``,
``DwellTimeAnalytics``, ``ZoneAnalytics`` and (optionally) a
``RealtimeAnalytics`` — gathers only the reports the enabled rules declare they
need, packages them verbatim into an immutable :class:`RuleContext`, and runs
each rule over it. A rule therefore sees the exact analytics value objects a
batch caller would.

Dependencies (and only these): the analytics abstractions and their domain value
objects, plus this layer's own ports / rules / errors. It never imports an
``EventRepository``, a storage backend, a driver, SQL, the event bus, or the
Dashboard Layer — so it depends purely on analytics abstractions and cannot
reach around them.

Concurrency: the engine's only mutable state is the set of enabled rule ids,
guarded by a lock. An evaluation copies that set under the lock, then gathers
reports (through the thread-safe, read-only analytics readers) and runs the
stateless rules without holding it, so any number of threads may call
:meth:`evaluate` while another toggles rules, with no data races. Rules execute
in registration order, so the findings are deterministic.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from typing import Callable, Optional, TypeVar

from analytics import (
    AnalyticsError,
    AnalyticsWindow,
    ConversionAnalytics,
    ConversionReport,
    DwellTimeAnalytics,
    DwellTimeReport,
    RealtimeAnalytics,
    RealtimeSnapshot,
    ZoneAnalytics,
    ZoneReport,
)

from business.ports.context import RuleContext
from business.ports.engine import RuleEngine
from business.ports.errors import RuleConfigurationError, RuleEvaluationError
from business.ports.models import (
    AnalyticsRequirement,
    RuleEvaluation,
    RuleMetadata,
    RuleResult,
)
from business.ports.rule import Rule

logger = logging.getLogger(__name__)

_R = TypeVar("_R")


class BusinessRuleEngine(RuleEngine):
    """
    Read-only rule engine over the Analytics Engine's abstractions.

    Args:
        rules: The rules to register, in the order they should execute. Each
            must be a :class:`Rule` with a unique ``rule_id``.
        conversion: The conversion-rate analytics reader (abstraction).
        dwell_time: The dwell-time analytics reader (abstraction).
        zone: The per-zone analytics reader (abstraction).
        realtime: Optional live analytics engine (abstraction). When ``None``,
            rules that require the realtime snapshot are skipped.
        tolerate_partial_failures: When ``True`` (the default), a failure is
            contained rather than aborting the evaluation: an analytics read that
            fails skips the rules that needed it, and a rule that raises while
            evaluating is isolated (recorded in
            :attr:`RuleEvaluation.failed_rule_ids`) so the remaining rules still
            run and a partial result is returned. When ``False``, the first such
            failure — an analytics read *or* a rule raising — is raised as a
            :class:`RuleEvaluationError` at the engine boundary.
        clock: A timezone-aware UTC ``datetime`` source used to stamp each
            evaluation. Injectable for deterministic testing; defaults to
            ``datetime.now(timezone.utc)``.

    Raises:
        RuleConfigurationError: A required analytics collaborator is missing or
            of the wrong type, ``realtime`` is provided but of the wrong type, a
            rule is not a :class:`Rule`, or two rules share a ``rule_id``.
    """

    def __init__(
        self,
        rules: Sequence[Rule],
        *,
        conversion: ConversionAnalytics,
        dwell_time: DwellTimeAnalytics,
        zone: ZoneAnalytics,
        realtime: Optional[RealtimeAnalytics] = None,
        tolerate_partial_failures: bool = True,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._require(conversion, ConversionAnalytics, "conversion")
        self._require(dwell_time, DwellTimeAnalytics, "dwell_time")
        self._require(zone, ZoneAnalytics, "zone")
        if realtime is not None and not isinstance(realtime, RealtimeAnalytics):
            raise RuleConfigurationError(
                "realtime must be a RealtimeAnalytics or None"
            )

        registered: list[Rule] = []
        index: dict[str, Rule] = {}
        for rule in rules:
            if not isinstance(rule, Rule):
                raise RuleConfigurationError("every rule must be a Rule")
            rule_id = rule.metadata.rule_id
            if rule_id in index:
                raise RuleConfigurationError(
                    f"duplicate rule_id: {rule_id!r}"
                )
            index[rule_id] = rule
            registered.append(rule)

        self._conversion = conversion
        self._dwell_time = dwell_time
        self._zone = zone
        self._realtime = realtime
        self._tolerate = tolerate_partial_failures
        self._clock = clock if clock is not None else _utc_now

        self._rules: tuple[Rule, ...] = tuple(registered)
        self._index = index

        # Only mutable state: which rules are enabled. Guarded by a lock so
        # evaluate() (reader) never races enable()/disable() (writers).
        self._lock = threading.RLock()
        self._enabled: set[str] = {
            rule.metadata.rule_id
            for rule in self._rules
            if rule.metadata.enabled
        }

    @staticmethod
    def _require(value: object, expected: type, name: str) -> None:
        if value is None:
            raise RuleConfigurationError(f"{name} analytics is required")
        if not isinstance(value, expected):
            raise RuleConfigurationError(
                f"{name} must be a {expected.__name__}"
            )

    # ── Introspection ─────────────────────────────────────────────────────
    def rule_metadata(self) -> tuple[RuleMetadata, ...]:
        """The metadata of every registered rule, in execution order."""
        return tuple(rule.metadata for rule in self._rules)

    @property
    def rule_ids(self) -> tuple[str, ...]:
        """The registered rule ids, in execution order."""
        return tuple(rule.metadata.rule_id for rule in self._rules)

    @property
    def has_realtime(self) -> bool:
        """Whether a live realtime analytics engine is wired in."""
        return self._realtime is not None

    def is_enabled(self, rule_id: str) -> bool:
        self._ensure_known(rule_id)
        with self._lock:
            return rule_id in self._enabled

    # ── Enable / disable ────────────────────────────────────────────────────
    def enable(self, rule_id: str) -> None:
        self._ensure_known(rule_id)
        with self._lock:
            self._enabled.add(rule_id)

    def disable(self, rule_id: str) -> None:
        self._ensure_known(rule_id)
        with self._lock:
            self._enabled.discard(rule_id)

    def _ensure_known(self, rule_id: str) -> None:
        if rule_id not in self._index:
            raise RuleConfigurationError(f"unknown rule_id: {rule_id!r}")

    # ── Evaluation ──────────────────────────────────────────────────────────
    def evaluate(
        self,
        window: AnalyticsWindow | None = None,
        *,
        rule_ids: Optional[Iterable[str]] = None,
    ) -> RuleEvaluation:
        resolved_window = window if window is not None else AnalyticsWindow()
        active = self._active_rules(rule_ids)

        needed: set[AnalyticsRequirement] = set()
        for rule in active:
            needed |= rule.requirements

        evaluated_at = self._now()
        context = self._gather(resolved_window, evaluated_at, needed)

        results: list[RuleResult] = []
        executed: list[str] = []
        skipped: list[str] = []
        failed: list[str] = []
        for rule in active:
            rule_id = rule.metadata.rule_id
            if not context.satisfies(rule.requirements):
                skipped.append(rule_id)
                continue
            findings = self._run_rule(rule, context)
            if findings is None:
                failed.append(rule_id)
                continue
            executed.append(rule_id)
            results.extend(findings)

        return RuleEvaluation(
            window=resolved_window,
            evaluated_at=evaluated_at,
            results=tuple(results),
            executed_rule_ids=tuple(executed),
            skipped_rule_ids=tuple(skipped),
            failed_rule_ids=tuple(failed),
        )

    def _run_rule(
        self, rule: Rule, context: RuleContext
    ) -> Optional[tuple[RuleResult, ...]]:
        """
        Evaluate one rule in isolation.

        A rule is untrusted plugin code: a bug in one rule must never abort the
        whole evaluation. Its failure is contained here — the full exception is
        logged server-side for diagnosis, then:

        * when the engine tolerates partial failures (the default), ``None`` is
          returned so the caller records the rule as *failed* and continues with
          the remaining rules, yielding a partial result; or
        * when the engine is strict, the failure is re-raised as a
          :class:`RuleEvaluationError` at the engine boundary, preserving the
          original exception as ``__cause__``.
        """
        rule_id = rule.metadata.rule_id
        try:
            return tuple(rule.evaluate(context))
        except Exception as exc:  # noqa: BLE001 - isolate untrusted rule code
            logger.exception(
                "business rule %r raised during evaluation", rule_id
            )
            if not self._tolerate:
                raise RuleEvaluationError(
                    f"rule {rule_id!r} failed during evaluation: {exc}"
                ) from exc
            return None

    def _active_rules(
        self, rule_ids: Optional[Iterable[str]]
    ) -> tuple[Rule, ...]:
        """The enabled rules to run, in registration order (subject to filter)."""
        selected: Optional[set[str]] = None
        if rule_ids is not None:
            selected = set()
            for rule_id in rule_ids:
                self._ensure_known(rule_id)
                selected.add(rule_id)

        with self._lock:
            enabled = frozenset(self._enabled)

        return tuple(
            rule
            for rule in self._rules
            if rule.metadata.rule_id in enabled
            and (selected is None or rule.metadata.rule_id in selected)
        )

    # ── Analytics gathering (issues the read-only analytics queries) ─────────
    def _gather(
        self,
        window: AnalyticsWindow,
        evaluated_at: datetime,
        needed: set[AnalyticsRequirement],
    ) -> RuleContext:
        conversion: Optional[ConversionReport] = None
        dwell: Optional[DwellTimeReport] = None
        zones: Optional[ZoneReport] = None
        realtime: Optional[RealtimeSnapshot] = None

        if AnalyticsRequirement.CONVERSION in needed:
            conversion = self._read(
                "conversion",
                lambda: self._conversion.conversion_rate(window),
            )
        if AnalyticsRequirement.DWELL_TIME in needed:
            dwell = self._read(
                "dwell_time", lambda: self._dwell_time.dwell_time(window)
            )
        if AnalyticsRequirement.ZONE in needed:
            zones = self._read(
                "zone", lambda: self._zone.zone_report(window)
            )
        if AnalyticsRequirement.REALTIME in needed and self._realtime is not None:
            realtime_engine = self._realtime
            realtime = self._read(
                "realtime", lambda: realtime_engine.snapshot(window)
            )

        return RuleContext(
            window=window,
            evaluated_at=evaluated_at,
            conversion=conversion,
            dwell=dwell,
            zones=zones,
            realtime=realtime,
        )

    def _read(self, name: str, read: Callable[[], _R]) -> Optional[_R]:
        """
        Run one analytics read, degrading or raising per configuration.

        Returns the report on success, or ``None`` when the read failed and the
        engine tolerates partial failures (the dependent rules are then skipped).
        """
        try:
            return read()
        except AnalyticsError as exc:
            if not self._tolerate:
                raise RuleEvaluationError(
                    f"failed to gather {name} analytics for rule evaluation: "
                    f"{exc}"
                ) from exc
            return None

    # ── Clock ─────────────────────────────────────────────────────────────
    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None:
            raise RuleConfigurationError(
                "clock must return a timezone-aware datetime"
            )
        return now


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


__all__ = ["BusinessRuleEngine"]
