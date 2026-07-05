"""
recommendation/factory.py
--------------------------
Composition helpers for the Recommendation Engine.

This is the single place that assembles the built-in providers into a wired,
ready-to-use recommendation engine, while every caller keeps depending only on
the ``RecommendationEngine`` abstraction (Dependency Inversion). Nothing here
leaks a concrete implementation to the caller: the builders return the
``RecommendationEngine`` abstraction, never ``ProviderRecommendationEngine``.

Two entry points are provided:

* :func:`build_default_providers` — construct the ordered built-in provider set
  from a :class:`RecommendationEngineConfig` (deterministic order).
* :func:`build_recommendation_engine` — build the default providers and wire the
  engine.

Every entry point depends only on this layer's own configuration and providers,
which in turn depend only on the Business Logic and Dashboard abstractions; the
Recommendation Engine never sees an ``EventRepository``, the Analytics Engine, a
storage backend, or SQL.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from recommendation.config import RecommendationEngineConfig
from recommendation.engine import ProviderRecommendationEngine
from recommendation.ports.engine import RecommendationEngine
from recommendation.ports.provider import RecommendationProvider
from recommendation.recommendations import (
    ImproveConversionProvider,
    IncreaseStaffingProvider,
    InvestigateSuspiciousActivityProvider,
    MonitorHighConversionProvider,
    OpenAdditionalCheckoutProvider,
    OptimizeInactiveZonesProvider,
    ReduceExcessiveDwellTimeProvider,
    ThresholdRecommendationProvider,
)


def build_default_providers(
    config: Optional[RecommendationEngineConfig] = None,
) -> tuple[RecommendationProvider, ...]:
    """
    Build the ordered built-in provider set from ``config``.

    The order is fixed and deterministic (highest-urgency domains first —
    security, then checkout, staffing, conversion, experience, layout,
    monitoring — and finally the configured threshold recommendations), so an
    engine built from it produces recommendations in a stable order.

    Args:
        config: The engine configuration supplying each provider's config.
            Defaults to an all-defaults :class:`RecommendationEngineConfig`.

    Returns:
        The providers, in deterministic execution order.
    """
    config = config if config is not None else RecommendationEngineConfig()
    providers: list[RecommendationProvider] = [
        InvestigateSuspiciousActivityProvider(
            config.investigate_suspicious_activity
        ),
        OpenAdditionalCheckoutProvider(config.open_additional_checkout),
        IncreaseStaffingProvider(config.increase_staffing),
        ImproveConversionProvider(config.improve_conversion),
        ReduceExcessiveDwellTimeProvider(config.reduce_excessive_dwell_time),
        OptimizeInactiveZonesProvider(config.optimize_inactive_zones),
        MonitorHighConversionProvider(config.monitor_high_conversion),
    ]
    providers.extend(
        ThresholdRecommendationProvider(recommendation)
        for recommendation in config.threshold_recommendations
    )
    return tuple(providers)


def build_recommendation_engine(
    config: Optional[RecommendationEngineConfig] = None,
    *,
    clock: Optional[Callable[[], datetime]] = None,
) -> RecommendationEngine:
    """
    Build a :class:`RecommendationEngine` from the built-in providers.

    Args:
        config: Engine configuration (per-provider configs + custom threshold
            recommendations). Defaults to an all-defaults
            :class:`RecommendationEngineConfig`.
        clock: A timezone-aware UTC ``datetime`` source used to stamp each
            report. Defaults to ``datetime.now(timezone.utc)``.

    Returns:
        A ready-to-use ``RecommendationEngine`` (the abstraction). The concrete
        implementation is an internal detail the caller never names.

    Raises:
        RecommendationConfigurationError: The provider wiring is invalid (e.g. a
            duplicate ``provider_id``).
    """
    config = config if config is not None else RecommendationEngineConfig()
    return ProviderRecommendationEngine(
        build_default_providers(config), clock=clock
    )


__all__ = ["build_default_providers", "build_recommendation_engine"]
