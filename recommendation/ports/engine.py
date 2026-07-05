"""
recommendation/ports/engine.py
-------------------------------
The :class:`RecommendationEngine` abstraction — the public facade a
recommendation consumer (a future notification service / REST API) programs
against.

``RecommendationEngine`` is expressed purely in domain terms: a reused
:class:`~business.RuleEvaluation` (and an optional
:class:`~dashboard.DashboardSnapshot` for presentation context) goes in, an
immutable :class:`~recommendation.ports.models.RecommendationReport` comes out.
No storage, query, analytics-reader, event-bus, or backend type appears in any
signature, and the engine evaluates no business rule itself — it *reuses* an
evaluation the Business Logic Layer already produced. Consumers depend on this
interface, never on the concrete
:class:`~recommendation.engine.ProviderRecommendationEngine`, so the
recommendation surface stays stable while the wiring behind it can evolve.

The engine also owns the *lifecycle* of individual providers (enable / disable),
which is why that is part of the port rather than a concrete-only detail.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from business import RuleEvaluation
from dashboard import DashboardSnapshot

from recommendation.ports.models import ProviderMetadata, RecommendationReport


class RecommendationEngine(ABC):
    """
    Abstract, read-only transformer of rule evaluations into recommendations.

    Behavioral contract (must hold for every implementation):

    * **Read-only** — producing recommendations never mutates the rule
      evaluation, the dashboard snapshot, the Business Logic Layer, or storage;
      it only reads the supplied value objects and runs pure providers.
    * **Reuse, not duplication** — the engine consumes an already-computed
      :class:`~business.RuleEvaluation`; it evaluates no rule and computes no
      analytics of its own.
    * **Deterministic order** — providers run in a fixed, deterministic order,
      and the returned recommendations preserve it, so two passes over equal
      inputs produce equal reports.
    * **Immutable output** — :meth:`recommend` returns a
      :class:`~recommendation.ports.models.RecommendationReport` value object
      that never changes afterwards.
    * **Pluggable & togglable** — individual providers can be enabled / disabled
      at runtime without recreating the engine; a disabled provider never runs.
    * **Thread safety** — implementations must be safe to call concurrently from
      multiple threads; a report reflects a consistent view.
    * **Domain-typed failures** — failures surface as
      ``recommendation.ports.errors.RecommendationError`` subclasses, never as
      raw business / dashboard / analytics / storage exceptions.
    """

    @abstractmethod
    def recommend(
        self,
        evaluation: RuleEvaluation,
        *,
        snapshot: Optional[DashboardSnapshot] = None,
    ) -> RecommendationReport:
        """
        Transform a rule evaluation into actionable recommendations.

        Args:
            evaluation: The reused :class:`~business.RuleEvaluation` whose
                findings drive the recommendations.
            snapshot: Optional :class:`~dashboard.DashboardSnapshot` supplying
                presentation context to providers that use it. Providers that
                *require* it are skipped when it is ``None``.

        Returns:
            An immutable :class:`~recommendation.ports.models.RecommendationReport`
            with the recommendations, in deterministic provider-execution order.

        Raises:
            RecommendationGenerationError: ``evaluation`` is not a
                ``RuleEvaluation``, ``snapshot`` is not a ``DashboardSnapshot``,
                or a provider failed while building a recommendation.
        """
        raise NotImplementedError

    @abstractmethod
    def provider_metadata(self) -> tuple[ProviderMetadata, ...]:
        """The metadata of every registered provider, in execution order."""
        raise NotImplementedError

    @abstractmethod
    def is_enabled(self, provider_id: str) -> bool:
        """
        Whether the provider ``provider_id`` is currently enabled.

        Raises:
            RecommendationConfigurationError: ``provider_id`` is not registered.
        """
        raise NotImplementedError

    @abstractmethod
    def enable(self, provider_id: str) -> None:
        """
        Enable the provider ``provider_id`` so it runs.

        Idempotent: enabling an already-enabled provider is a no-op.

        Raises:
            RecommendationConfigurationError: ``provider_id`` is not registered.
        """
        raise NotImplementedError

    @abstractmethod
    def disable(self, provider_id: str) -> None:
        """
        Disable the provider ``provider_id`` so it does not run.

        Idempotent: disabling an already-disabled provider is a no-op.

        Raises:
            RecommendationConfigurationError: ``provider_id`` is not registered.
        """
        raise NotImplementedError


__all__ = ["RecommendationEngine"]
