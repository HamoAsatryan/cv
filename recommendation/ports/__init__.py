"""
recommendation.ports
---------------------
The stable core of the Recommendation Engine: the recommendation abstractions
(:class:`RecommendationProvider`, :class:`RecommendationEngine`), their value
objects (:class:`RecommendationContext`, :class:`ProviderMetadata`,
:class:`Recommendation`, :class:`RecommendationReport`, :class:`SuggestedAction`),
the :class:`RecommendationCategory` enumeration, and the recommendation error
hierarchy.

This package depends only on the Business Logic Layer's abstractions (the
``RuleEvaluation`` / ``RuleResult`` / ``Severity`` value objects it transforms)
and, optionally, the Dashboard Layer's ``DashboardSnapshot`` for presentation
context. It contains no storage, database, analytics, or backend code; the
dependency direction points inward.
"""

from __future__ import annotations

from recommendation.ports.context import RecommendationContext
from recommendation.ports.engine import RecommendationEngine
from recommendation.ports.errors import (
    RecommendationConfigurationError,
    RecommendationError,
    RecommendationGenerationError,
)
from recommendation.ports.models import (
    ProviderMetadata,
    Recommendation,
    RecommendationCategory,
    RecommendationReport,
    SuggestedAction,
)
from recommendation.ports.provider import RecommendationProvider

__all__ = [
    "RecommendationError",
    "RecommendationConfigurationError",
    "RecommendationGenerationError",
    "RecommendationCategory",
    "SuggestedAction",
    "ProviderMetadata",
    "Recommendation",
    "RecommendationReport",
    "RecommendationContext",
    "RecommendationProvider",
    "RecommendationEngine",
]
