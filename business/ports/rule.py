"""
business/ports/rule.py
-----------------------
The :class:`Rule` abstraction — the pluggable, independently testable unit of
the rule engine (PLATFORM_ARCHITECTURE §1.5).

A rule is a small, self-contained policy that inspects the Analytics Engine's
read-only reports (via a :class:`~business.ports.context.RuleContext`) and emits
zero or more immutable :class:`~business.ports.models.RuleResult` findings. Rules
are the platform's Open/Closed seam: a new business policy is a new ``Rule``
subclass registered with the engine, with no edit to the engine or to any other
rule.

Contract every rule must honour:

* **Read-only** — a rule only reads the context's reports; it never mutates the
  analytics reports, the engine, or any shared state. Given the same context it
  returns equal findings (referential transparency), which is what makes rules
  independently unit-testable with a hand-built context.
* **Declares its inputs** — :attr:`requirements` states exactly which analytics
  reports the rule reads, so the engine gathers only what is needed and can skip
  the rule when an input is unavailable.
* **Immutable output** — findings are :class:`RuleResult` value objects stamped
  with the context's timestamp and window.
* **No analytics computation** — a rule reads report *values*; it never
  re-derives a metric (e.g. it reads ``ConversionReport.conversion_rate`` rather
  than recomputing purchases / visitors), so analytics logic is never
  duplicated.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Sequence
from typing import Optional

from business.ports.context import RuleContext
from business.ports.models import (
    AnalyticsRequirement,
    RuleMetadata,
    RuleResult,
    Severity,
)


class Rule(ABC):
    """
    Abstract, read-only business rule evaluated over analytics reports.

    Subclasses implement :attr:`metadata` (identity / category / default
    severity), :attr:`requirements` (the analytics reports they read), and
    :meth:`evaluate` (the policy). The :meth:`finding` helper builds a
    consistent :class:`RuleResult` from the rule's metadata and the context.
    """

    @property
    @abstractmethod
    def metadata(self) -> RuleMetadata:
        """The rule's immutable identity and defaults."""
        raise NotImplementedError

    @property
    def rule_id(self) -> str:
        """The rule's stable, unique identifier (from :attr:`metadata`)."""
        return self.metadata.rule_id

    @property
    def requirements(self) -> frozenset[AnalyticsRequirement]:
        """
        The analytics reports this rule reads.

        The engine gathers the union of the requirements of the enabled rules
        and skips any rule whose requirements it could not gather. The default
        is the empty set (a rule that needs no analytics input); concrete rules
        override it.
        """
        return frozenset()

    @abstractmethod
    def evaluate(self, context: RuleContext) -> tuple[RuleResult, ...]:
        """
        Evaluate the rule against ``context`` and return its findings.

        Args:
            context: The immutable analytics reports to evaluate. The engine
                guarantees every report named in :attr:`requirements` is present
                (non-``None``) before calling this, so a rule may safely use the
                matching ``context.require_*`` accessor.

        Returns:
            A tuple of :class:`RuleResult` findings in a deterministic order
            (empty when the rule's condition does not hold). A rule must never
            mutate ``context`` or any of its reports.
        """
        raise NotImplementedError

    # ── Finding helper (keeps result construction consistent) ───────────────
    def finding(
        self,
        context: RuleContext,
        *,
        message: str,
        severity: Optional[Severity] = None,
        subject: Optional[str] = None,
        metrics: Iterable[tuple[str, float]] = (),
        tags: Optional[Sequence[str]] = None,
    ) -> RuleResult:
        """
        Build a :class:`RuleResult` from this rule's metadata and ``context``.

        Fills in ``rule_id`` / ``rule_name`` / ``category`` / ``created_at`` /
        ``window`` from the rule's metadata and the context, so every finding a
        rule emits is consistent and correctly stamped.

        Args:
            context: The context being evaluated (supplies the timestamp and
                window).
            message: Human-readable description of the finding.
            severity: Overrides the rule's :attr:`RuleMetadata.default_severity`
                for this finding when given.
            subject: The entity the finding is about (e.g. a zone name), or
                ``None`` for a store-wide finding.
            metrics: Numeric ``(name, value)`` evidence backing the finding.
            tags: Overrides the rule's default tags for this finding when given.

        Returns:
            The immutable :class:`RuleResult`.
        """
        meta = self.metadata
        return RuleResult(
            rule_id=meta.rule_id,
            rule_name=meta.name,
            category=meta.category,
            severity=severity if severity is not None else meta.default_severity,
            message=message,
            created_at=context.evaluated_at,
            window=context.window,
            subject=subject,
            metrics=tuple(metrics),
            tags=meta.tags if tags is None else tuple(tags),
        )


__all__ = ["Rule"]
