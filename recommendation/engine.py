"""
recommendation/engine.py
-------------------------
The concrete Recommendation Engine: a read-only transformer that runs pluggable
providers over a Business Logic ``RuleEvaluation`` and returns immutable
recommendations.

``ProviderRecommendationEngine`` implements the ``RecommendationEngine`` port.
Its guiding principle is **reuse, not duplication** (PLATFORM_ARCHITECTURE
§1.5/§1.6): it evaluates no rule and computes no metric itself. Instead it
consumes an already-computed :class:`~business.RuleEvaluation` (and, optionally,
a :class:`~dashboard.DashboardSnapshot` for presentation context), packages them
verbatim into an immutable :class:`~recommendation.ports.context.RecommendationContext`,
and runs each enabled provider over it, in a fixed registration order, collecting
the immutable recommendations.

Dependencies (and only these): the Business Logic abstractions
(``RuleEvaluation``), the Dashboard abstraction (``DashboardSnapshot``), and this
layer's own ports / providers / errors. It never imports an ``EventRepository``,
the Analytics Engine, a storage backend, a driver, SQL, or the event bus — so it
depends purely on the two abstractions above and cannot reach around them.

Concurrency: the engine's only mutable state is the set of enabled provider ids,
guarded by a lock. A ``recommend`` call copies that set under the lock, then runs
the stateless providers over the immutable context without holding it, so any
number of threads may call :meth:`recommend` while another toggles providers,
with no data races. Providers execute in registration order, so recommendations
are deterministic.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Callable, Optional

from business import RuleEvaluation
from dashboard import DashboardSnapshot

from recommendation.ports.context import RecommendationContext
from recommendation.ports.engine import RecommendationEngine
from recommendation.ports.errors import (
    RecommendationConfigurationError,
    RecommendationGenerationError,
)
from recommendation.ports.models import (
    ProviderMetadata,
    Recommendation,
    RecommendationReport,
)
from recommendation.ports.provider import RecommendationProvider


class ProviderRecommendationEngine(RecommendationEngine):
    """
    Read-only recommendation engine over pluggable providers.

    Args:
        providers: The providers to register, in the order they should run. Each
            must be a :class:`RecommendationProvider` with a unique
            ``provider_id``.
        clock: A timezone-aware UTC ``datetime`` source used to stamp each
            report. Injectable for deterministic testing; defaults to
            ``datetime.now(timezone.utc)``.

    Raises:
        RecommendationConfigurationError: A provider is not a
            :class:`RecommendationProvider`, or two providers share a
            ``provider_id``.
    """

    def __init__(
        self,
        providers: Sequence[RecommendationProvider],
        *,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        registered: list[RecommendationProvider] = []
        index: dict[str, RecommendationProvider] = {}
        for provider in providers:
            if not isinstance(provider, RecommendationProvider):
                raise RecommendationConfigurationError(
                    "every provider must be a RecommendationProvider"
                )
            provider_id = provider.metadata.provider_id
            if provider_id in index:
                raise RecommendationConfigurationError(
                    f"duplicate provider_id: {provider_id!r}"
                )
            index[provider_id] = provider
            registered.append(provider)

        self._providers: tuple[RecommendationProvider, ...] = tuple(registered)
        self._index = index
        self._clock = clock if clock is not None else _utc_now

        # Only mutable state: which providers are enabled. Guarded by a lock so
        # recommend() (reader) never races enable()/disable() (writers).
        self._lock = threading.RLock()
        self._enabled: set[str] = {
            provider.metadata.provider_id
            for provider in self._providers
            if provider.metadata.enabled
        }

    # ── Introspection ─────────────────────────────────────────────────────
    def provider_metadata(self) -> tuple[ProviderMetadata, ...]:
        """The metadata of every registered provider, in execution order."""
        return tuple(provider.metadata for provider in self._providers)

    @property
    def provider_ids(self) -> tuple[str, ...]:
        """The registered provider ids, in execution order."""
        return tuple(
            provider.metadata.provider_id for provider in self._providers
        )

    def is_enabled(self, provider_id: str) -> bool:
        self._ensure_known(provider_id)
        with self._lock:
            return provider_id in self._enabled

    # ── Enable / disable ────────────────────────────────────────────────────
    def enable(self, provider_id: str) -> None:
        self._ensure_known(provider_id)
        with self._lock:
            self._enabled.add(provider_id)

    def disable(self, provider_id: str) -> None:
        self._ensure_known(provider_id)
        with self._lock:
            self._enabled.discard(provider_id)

    def _ensure_known(self, provider_id: str) -> None:
        if provider_id not in self._index:
            raise RecommendationConfigurationError(
                f"unknown provider_id: {provider_id!r}"
            )

    # ── Generation ──────────────────────────────────────────────────────────
    def recommend(
        self,
        evaluation: RuleEvaluation,
        *,
        snapshot: Optional[DashboardSnapshot] = None,
    ) -> RecommendationReport:
        if not isinstance(evaluation, RuleEvaluation):
            raise RecommendationGenerationError(
                "evaluation must be a RuleEvaluation"
            )
        if snapshot is not None and not isinstance(snapshot, DashboardSnapshot):
            raise RecommendationGenerationError(
                "snapshot must be a DashboardSnapshot or None"
            )

        generated_at = self._now()
        context = RecommendationContext(
            evaluation=evaluation,
            generated_at=generated_at,
            snapshot=snapshot,
        )

        with self._lock:
            enabled = frozenset(self._enabled)

        recommendations: list[Recommendation] = []
        executed: list[str] = []
        skipped: list[str] = []
        for provider in self._providers:
            provider_id = provider.metadata.provider_id
            if provider_id not in enabled:
                continue
            if provider.requires_snapshot and snapshot is None:
                skipped.append(provider_id)
                continue
            produced = self._run(provider, context)
            if produced:
                recommendations.extend(produced)
                executed.append(provider_id)
            else:
                skipped.append(provider_id)

        return RecommendationReport(
            generated_at=generated_at,
            recommendations=tuple(recommendations),
            executed_provider_ids=tuple(executed),
            skipped_provider_ids=tuple(skipped),
        )

    @staticmethod
    def _run(
        provider: RecommendationProvider, context: RecommendationContext
    ) -> tuple[Recommendation, ...]:
        """Run one provider, translating any failure to a domain error."""
        try:
            return provider.recommend(context)
        except RecommendationGenerationError:
            raise
        except Exception as exc:  # noqa: BLE001 - translate at the boundary
            raise RecommendationGenerationError(
                f"provider {provider.metadata.provider_id!r} failed to produce "
                f"recommendations: {exc}"
            ) from exc

    # ── Clock ─────────────────────────────────────────────────────────────
    def _now(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None:
            raise RecommendationConfigurationError(
                "clock must return a timezone-aware datetime"
            )
        return now


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


__all__ = ["ProviderRecommendationEngine"]
