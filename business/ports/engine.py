"""
business/ports/engine.py
-------------------------
The :class:`RuleEngine` abstraction — the public facade a Business Logic
consumer (a future Recommendation Engine / REST API, PLATFORM_ARCHITECTURE §1.5)
programs against.

``RuleEngine`` is expressed purely in domain terms: an :class:`AnalyticsWindow`
(and an optional rule-id filter) goes in, an immutable :class:`RuleEvaluation`
comes out. No storage, query, analytics-reader, event-bus, or backend type
appears in any signature. Consumers depend on this interface, never on the
concrete :class:`~business.rule_engine.BusinessRuleEngine`, so the business
surface stays stable while the wiring behind it can evolve.

The engine also owns the *lifecycle* of individual rules (enable / disable),
which is why that is part of the port rather than a concrete-only detail.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Optional

from analytics import AnalyticsWindow

from business.ports.models import RuleEvaluation, RuleMetadata


class RuleEngine(ABC):
    """
    Abstract, read-only evaluator of pluggable business rules over analytics.

    Behavioral contract (must hold for every implementation):

    * **Read-only** — evaluating rules never mutates the analytics engine or
      storage; it only issues read-only analytics queries and runs pure rules.
    * **Reuse, not duplication** — the reports the rules read are the exact
      analytics value objects the Analytics Engine computes; the engine performs
      no metric calculation of its own.
    * **Deterministic order** — rules execute in a fixed, deterministic order,
      and the returned findings preserve it, so two evaluations of the same data
      produce equal results.
    * **Immutable output** — :meth:`evaluate` returns a :class:`RuleEvaluation`
      value object that never changes afterwards.
    * **Pluggable & togglable** — individual rules can be enabled / disabled at
      runtime without recreating the engine; a disabled rule is never evaluated.
    * **Thread safety** — implementations must be safe to call concurrently from
      multiple threads; an evaluation reflects a consistent view.
    * **Domain-typed failures** — failures surface as
      ``business.ports.errors.BusinessError`` subclasses, never as raw
      analytics / storage / driver exceptions.
    """

    @abstractmethod
    def evaluate(
        self,
        window: AnalyticsWindow | None = None,
        *,
        rule_ids: Optional[Iterable[str]] = None,
    ) -> RuleEvaluation:
        """
        Evaluate the enabled rules over the selected analytics window.

        Args:
            window: Time-range and source selection every rule is evaluated
                over. ``None`` (the default) means all analytics data,
                equivalent to ``AnalyticsWindow()``.
            rule_ids: Restrict this pass to these rule ids (still subject to each
                being enabled), preserving deterministic order. ``None`` (the
                default) evaluates every enabled rule.

        Returns:
            An immutable :class:`RuleEvaluation` with the findings, in
            deterministic rule-execution order.

        Raises:
            RuleConfigurationError: A named rule id is not registered.
            RuleEvaluationError: A required analytics read failed and the engine
                is configured not to degrade gracefully.
        """
        raise NotImplementedError

    @abstractmethod
    def rule_metadata(self) -> tuple[RuleMetadata, ...]:
        """The metadata of every registered rule, in execution order."""
        raise NotImplementedError

    @abstractmethod
    def is_enabled(self, rule_id: str) -> bool:
        """
        Whether the rule ``rule_id`` is currently enabled.

        Raises:
            RuleConfigurationError: ``rule_id`` is not registered.
        """
        raise NotImplementedError

    @abstractmethod
    def enable(self, rule_id: str) -> None:
        """
        Enable the rule ``rule_id`` so it is evaluated.

        Idempotent: enabling an already-enabled rule is a no-op.

        Raises:
            RuleConfigurationError: ``rule_id`` is not registered.
        """
        raise NotImplementedError

    @abstractmethod
    def disable(self, rule_id: str) -> None:
        """
        Disable the rule ``rule_id`` so it is not evaluated.

        Idempotent: disabling an already-disabled rule is a no-op.

        Raises:
            RuleConfigurationError: ``rule_id`` is not registered.
        """
        raise NotImplementedError


__all__ = ["RuleEngine"]
