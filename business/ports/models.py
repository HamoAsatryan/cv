"""
business/ports/models.py
-------------------------
The Business Logic Layer's immutable value objects: the :class:`Severity` and
:class:`RuleCategory` enumerations, the :class:`AnalyticsRequirement` selector,
the :class:`RuleMetadata` descriptor, the :class:`RuleResult` a rule emits, and
the aggregated :class:`RuleEvaluation` the engine returns.

Design intent (PLATFORM_ARCHITECTURE §1.5):

* **Immutable & thread-safe** — every model is a frozen, slotted dataclass of
  immutable fields, so a result can be safely handed to another thread, cached,
  compared, or hashed without any risk of mutation. Rules never mutate the
  Analytics Engine; they only *read* its reports and return these value objects.
* **Backend-neutral** — the models reference only the analytics abstraction's
  ``AnalyticsWindow`` (for traceability of what a result was computed over); no
  storage, query, database, or event-bus type appears here.
* **Deterministic** — collections are normalised to tuples so equality and
  ordering are stable across runs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional

from analytics import AnalyticsWindow


class Severity(Enum):
    """
    The severity of a rule finding, from least to most urgent.

    A total order is provided via :attr:`level` and :meth:`is_at_least` so
    findings can be filtered ("at least ``HIGH``") and combined ("the worst
    severity across an evaluation") deterministically.
    """

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def level(self) -> int:
        """The severity's ordinal rank (``INFO`` = 0 … ``CRITICAL`` = 4)."""
        return _SEVERITY_LEVELS[self]

    def is_at_least(self, other: "Severity") -> bool:
        """Whether this severity is at least as urgent as ``other``."""
        return self.level >= other.level


_SEVERITY_LEVELS: dict[Severity, int] = {
    Severity.INFO: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


def worst_severity(*severities: Severity) -> Optional[Severity]:
    """
    Return the most urgent of ``severities``, or ``None`` if none are given.

    Used to collapse an evaluation's findings into a single headline severity.
    """
    worst: Optional[Severity] = None
    for severity in severities:
        if worst is None or severity.level > worst.level:
            worst = severity
    return worst


class RuleCategory(Enum):
    """
    The business domain a rule belongs to.

    Categories group findings for routing / reporting (e.g. a security desk
    subscribes to ``SECURITY`` findings, a store manager to ``CONVERSION`` and
    ``OPERATIONS``). ``CUSTOM`` is reserved for user-configured threshold
    alerts that do not fit a built-in domain.
    """

    SECURITY = "security"
    CONVERSION = "conversion"
    OPERATIONS = "operations"
    EXPERIENCE = "experience"
    CAPACITY = "capacity"
    CUSTOM = "custom"


class AnalyticsRequirement(Enum):
    """
    An analytics report a rule needs in order to evaluate.

    A rule declares the set of reports it consumes (see
    :attr:`~business.ports.rule.Rule.requirements`); the engine gathers only the
    union of the requirements of the enabled rules, then hands each rule a
    :class:`~business.ports.context.RuleContext` guaranteed to carry the reports
    that rule asked for. A rule whose requirements cannot be gathered (e.g. its
    analytics collaborator is not wired) is skipped rather than erroring.
    """

    CONVERSION = "conversion"
    DWELL_TIME = "dwell_time"
    ZONE = "zone"
    REALTIME = "realtime"


@dataclass(frozen=True, slots=True)
class RuleMetadata:
    """
    Immutable descriptor of a rule's identity and defaults.

    Attributes:
        rule_id: Stable, unique identifier of the rule within an engine (used to
            enable / disable and to reference findings). Non-empty.
        name: Human-readable rule name.
        category: The :class:`RuleCategory` the rule's findings belong to.
        default_severity: The :class:`Severity` a finding is emitted with unless
            a rule overrides it per finding.
        description: Human-readable explanation of what the rule detects.
        enabled: Whether the rule is active by default when registered with an
            engine. A disabled rule is registered but not evaluated until it is
            enabled. Defaults to ``True``.
        tags: Free-form, immutable labels for routing / filtering.

    Raises:
        ValueError: ``rule_id`` or ``name`` is empty, ``category`` is not a
            :class:`RuleCategory`, or ``default_severity`` is not a
            :class:`Severity`.
    """

    rule_id: str
    name: str
    category: RuleCategory
    default_severity: Severity
    description: str = ""
    enabled: bool = True
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "tags", tuple(self.tags))
        if not self.rule_id:
            raise ValueError("rule_id must be a non-empty string")
        if not self.name:
            raise ValueError("name must be a non-empty string")
        if not isinstance(self.category, RuleCategory):
            raise ValueError("category must be a RuleCategory")
        if not isinstance(self.default_severity, Severity):
            raise ValueError("default_severity must be a Severity")


@dataclass(frozen=True, slots=True)
class RuleResult:
    """
    Immutable finding produced by a rule when its condition holds.

    A result is a value object: producing one never mutates the rule, the
    engine, or the analytics reports it was derived from, and the returned
    object never changes afterwards. Every emitted result represents a triggered
    finding (a rule that finds nothing returns an empty tuple).

    Attributes:
        rule_id: Identifier of the rule that produced the finding.
        rule_name: Human-readable name of the producing rule.
        category: The :class:`RuleCategory` of the finding.
        severity: The :class:`Severity` of the finding.
        message: Human-readable description of what was detected.
        created_at: Timezone-aware UTC instant the finding was produced (the
            evaluation's timestamp, so all findings from one pass agree).
        window: The :class:`AnalyticsWindow` the finding was evaluated over.
        subject: The entity the finding is about (e.g. a zone or source name),
            or ``None`` for a store-wide finding.
        metrics: Ascending ``(name, value)`` numeric evidence pairs backing the
            finding (e.g. ``("conversion_rate", 0.02)``), sorted by name so the
            result stays deterministic and hashable.
        tags: Free-form, immutable labels carried over from the rule.

    Raises:
        ValueError: ``rule_id``, ``rule_name``, or ``message`` is empty,
            ``category`` / ``severity`` are the wrong type, ``created_at`` is
            not timezone-aware, ``window`` is not an ``AnalyticsWindow``, or a
            metric value is not finite.
    """

    rule_id: str
    rule_name: str
    category: RuleCategory
    severity: Severity
    message: str
    created_at: datetime
    window: AnalyticsWindow
    subject: Optional[str] = None
    metrics: tuple[tuple[str, float], ...] = ()
    tags: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "metrics",
            tuple(
                sorted(
                    ((str(name), float(value)) for name, value in self.metrics),
                    key=lambda pair: pair[0],
                )
            ),
        )
        object.__setattr__(self, "tags", tuple(self.tags))

        if not self.rule_id:
            raise ValueError("rule_id must be a non-empty string")
        if not self.rule_name:
            raise ValueError("rule_name must be a non-empty string")
        if not self.message:
            raise ValueError("message must be a non-empty string")
        if not isinstance(self.category, RuleCategory):
            raise ValueError("category must be a RuleCategory")
        if not isinstance(self.severity, Severity):
            raise ValueError("severity must be a Severity")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if not isinstance(self.window, AnalyticsWindow):
            raise ValueError("window must be an AnalyticsWindow")
        for name, value in self.metrics:
            if not math.isfinite(value):
                raise ValueError(f"metric {name!r} must be finite")

    def metric(self, name: str) -> Optional[float]:
        """Return the value of metric ``name``, or ``None`` if it is absent."""
        for metric_name, value in self.metrics:
            if metric_name == name:
                return value
        return None

    @property
    def metric_map(self) -> dict[str, float]:
        """The metrics as a plain ``{name: value}`` dict (a fresh copy)."""
        return {name: value for name, value in self.metrics}


@dataclass(frozen=True, slots=True)
class RuleEvaluation:
    """
    Immutable result of one engine evaluation pass.

    Bundles every finding produced by the enabled rules over a single
    :class:`AnalyticsWindow`, together with which rules ran and which were
    skipped (because their required analytics reports could not be gathered).
    The findings preserve deterministic rule-execution order.

    Attributes:
        window: The :class:`AnalyticsWindow` every rule was evaluated over.
        evaluated_at: Timezone-aware UTC instant the pass was produced (shared
            by every finding's :attr:`RuleResult.created_at`).
        results: The findings, in deterministic rule-execution order.
        executed_rule_ids: Rule ids that were evaluated this pass, in order.
        skipped_rule_ids: Enabled rule ids that were skipped this pass because
            a required analytics report was unavailable, in order.
        failed_rule_ids: Enabled rule ids that raised while evaluating this pass
            and were isolated (their failure did not abort the pass), in order.
            Only populated when the engine tolerates partial failures; in strict
            mode a rule failure is raised as a ``RuleEvaluationError`` instead.

    Raises:
        ValueError: ``evaluated_at`` is not timezone-aware or ``window`` is not
            an ``AnalyticsWindow``.
    """

    window: AnalyticsWindow
    evaluated_at: datetime
    results: tuple[RuleResult, ...]
    executed_rule_ids: tuple[str, ...]
    skipped_rule_ids: tuple[str, ...] = ()
    failed_rule_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "results", tuple(self.results))
        object.__setattr__(
            self, "executed_rule_ids", tuple(self.executed_rule_ids)
        )
        object.__setattr__(
            self, "skipped_rule_ids", tuple(self.skipped_rule_ids)
        )
        object.__setattr__(
            self, "failed_rule_ids", tuple(self.failed_rule_ids)
        )
        if self.evaluated_at.tzinfo is None:
            raise ValueError("evaluated_at must be timezone-aware")
        if not isinstance(self.window, AnalyticsWindow):
            raise ValueError("window must be an AnalyticsWindow")

    @property
    def is_triggered(self) -> bool:
        """Whether any rule produced at least one finding this pass."""
        return bool(self.results)

    @property
    def worst_severity(self) -> Optional[Severity]:
        """The most urgent severity across all findings, or ``None`` if none."""
        return worst_severity(*(result.severity for result in self.results))

    def for_rule(self, rule_id: str) -> tuple[RuleResult, ...]:
        """Return the findings produced by ``rule_id``, in order."""
        return tuple(r for r in self.results if r.rule_id == rule_id)

    def by_category(self, category: RuleCategory) -> tuple[RuleResult, ...]:
        """Return the findings in ``category``, in order."""
        return tuple(r for r in self.results if r.category is category)

    def by_severity(
        self, minimum: Severity = Severity.INFO
    ) -> tuple[RuleResult, ...]:
        """Return the findings whose severity is at least ``minimum``, in order."""
        return tuple(
            r for r in self.results if r.severity.is_at_least(minimum)
        )


__all__ = [
    "Severity",
    "worst_severity",
    "RuleCategory",
    "AnalyticsRequirement",
    "RuleMetadata",
    "RuleResult",
    "RuleEvaluation",
]
