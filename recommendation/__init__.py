"""
recommendation
--------------
Public facade for the Recommendation Engine (PLATFORM_ARCHITECTURE §1.5/§1.6:
turning operational decisions into actionable recommendations for the UI /
notification layer).

The Recommendation Engine transforms the Business Logic Layer's read-only
``RuleEvaluation`` findings into actionable, prioritised recommendations. It is a
Clean Architecture layer that depends **exclusively** on the Business Logic
abstractions (``RuleEvaluation`` / ``RuleResult`` / ``Severity``) and,
optionally, the Dashboard abstraction (``DashboardSnapshot``) for presentation
context: it never touches an ``EventRepository``, the Analytics Engine, a storage
backend, a driver, or SQL; it evaluates no business rule and computes no
analytics of its own (it *reuses* an evaluation the Business Logic Layer already
produced). The dependency direction points inward, so neither the Storage
System, the Analytics Engine, the Business Logic Layer, nor the Dashboard gains a
dependency on it.

Delivered here:

* the recommendation *abstractions* — the ``RecommendationProvider`` plug and the
  ``RecommendationEngine`` facade, expressed purely in domain terms
  (``RuleEvaluation`` in, immutable ``RecommendationReport`` out);
* the immutable *value objects* — ``RecommendationContext`` (the evidence a
  provider reads), ``Recommendation`` (an actionable DTO with id, title,
  description, severity, priority, category, confidence, rationale, supporting
  rule ids, timestamp, suggested actions, and metadata), ``SuggestedAction``,
  ``ProviderMetadata`` (provider identity), ``RecommendationReport`` (a pass), and
  the ``RecommendationCategory`` enumeration;
* the *engine* — ``ProviderRecommendationEngine``, a read-only, thread-safe
  transformer that runs the enabled providers in a deterministic order and
  returns immutable recommendations, with per-provider enable/disable;
* the built-in *providers* and their configs — increase staffing, open additional
  checkout, investigate suspicious activity, optimize inactive zones, reduce
  excessive dwell time, improve conversion, monitor high-conversion anomalies,
  and a configurable threshold-driven recommendation;
* the *configuration* — the immutable ``RecommendationEngineConfig``;
* the *composition* helpers — ``build_default_providers`` and
  ``build_recommendation_engine``, which return the ``RecommendationEngine``
  abstraction;
* the recommendation *error* hierarchy (``RecommendationError`` and subclasses).

Consumers (a future notification service / REST API / Web UI) depend on the
``RecommendationEngine`` and ``RecommendationProvider`` abstractions, never on the
concrete ``ProviderRecommendationEngine``.
"""

from __future__ import annotations

from recommendation.config import RecommendationEngineConfig
from recommendation.engine import ProviderRecommendationEngine
from recommendation.factory import (
    build_default_providers,
    build_recommendation_engine,
)
from recommendation.ports import (
    ProviderMetadata,
    Recommendation,
    RecommendationCategory,
    RecommendationConfigurationError,
    RecommendationContext,
    RecommendationEngine,
    RecommendationError,
    RecommendationGenerationError,
    RecommendationProvider,
    RecommendationReport,
    SuggestedAction,
)
from recommendation.recommendations import (
    ImproveConversionConfig,
    ImproveConversionProvider,
    IncreaseStaffingConfig,
    IncreaseStaffingProvider,
    InvestigateSuspiciousActivityConfig,
    InvestigateSuspiciousActivityProvider,
    MonitorHighConversionConfig,
    MonitorHighConversionProvider,
    OpenAdditionalCheckoutConfig,
    OpenAdditionalCheckoutProvider,
    OptimizeInactiveZonesConfig,
    OptimizeInactiveZonesProvider,
    ReduceExcessiveDwellTimeConfig,
    ReduceExcessiveDwellTimeProvider,
    ThresholdRecommendationConfig,
    ThresholdRecommendationProvider,
)

__all__ = [
    # Abstractions
    "RecommendationProvider",
    "RecommendationEngine",
    # Value objects
    "RecommendationContext",
    "Recommendation",
    "SuggestedAction",
    "ProviderMetadata",
    "RecommendationReport",
    "RecommendationCategory",
    # Engine + config
    "ProviderRecommendationEngine",
    "RecommendationEngineConfig",
    # Composition
    "build_default_providers",
    "build_recommendation_engine",
    # Built-in providers + configs
    "IncreaseStaffingConfig",
    "IncreaseStaffingProvider",
    "OpenAdditionalCheckoutConfig",
    "OpenAdditionalCheckoutProvider",
    "InvestigateSuspiciousActivityConfig",
    "InvestigateSuspiciousActivityProvider",
    "OptimizeInactiveZonesConfig",
    "OptimizeInactiveZonesProvider",
    "ReduceExcessiveDwellTimeConfig",
    "ReduceExcessiveDwellTimeProvider",
    "ImproveConversionConfig",
    "ImproveConversionProvider",
    "MonitorHighConversionConfig",
    "MonitorHighConversionProvider",
    "ThresholdRecommendationConfig",
    "ThresholdRecommendationProvider",
    # Errors
    "RecommendationError",
    "RecommendationConfigurationError",
    "RecommendationGenerationError",
]
