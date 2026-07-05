"""
recommendation/ports/errors.py
-------------------------------
Domain-level recommendation-engine exception hierarchy.

The Recommendation Engine (PLATFORM_ARCHITECTURE §1.5/§1.6) turns the Business
Logic Layer's ``RuleEvaluation`` findings into actionable recommendations. It
reads **exclusively** through the business abstractions (``RuleEvaluation`` /
``RuleResult`` / ``Severity``) and, optionally, the dashboard abstraction
(``DashboardSnapshot``) for presentation context; it never touches an
``EventRepository``, the Analytics Engine, a storage backend, a driver, or SQL,
it evaluates no business rule itself, and it computes no analytics.

Because a recommendation is a pure, deterministic transformation of an
already-computed ``RuleEvaluation``, the engine performs no I/O and therefore
has only *configuration/wiring* failures to report. Consumers depend on this
domain hierarchy rather than on any lower-layer error type, keeping the
dependency direction pointing inward.

Hierarchy::

    RecommendationError                  (base — all recommendation failures)
    ├── RecommendationConfigurationError (invalid provider / engine wiring)
    └── RecommendationGenerationError    (producing recommendations failed)
"""

from __future__ import annotations


class RecommendationError(Exception):
    """Base class for every failure raised by the Recommendation Engine."""


class RecommendationConfigurationError(RecommendationError):
    """
    Invalid or unusable recommendation provider / engine configuration or wiring.

    Raised when the engine is constructed with a provider that is not a
    :class:`~recommendation.ports.provider.RecommendationProvider`, a duplicate
    or empty ``provider_id``, an invalid priority / confidence, or when a caller
    references a provider that is not registered. It is a
    :class:`RecommendationError` so a composition root can catch every
    recommendation failure with one ``except``.
    """


class RecommendationGenerationError(RecommendationError):
    """
    Producing recommendations from a rule evaluation failed.

    Raised when the engine is asked to transform something that is not a
    :class:`~business.RuleEvaluation`, when a supplied presentation context is
    not a :class:`~dashboard.DashboardSnapshot`, or when a provider raises while
    building a recommendation. The original error, when any, is preserved as the
    ``__cause__`` so callers can inspect it without importing a lower layer's
    error types.
    """


__all__ = [
    "RecommendationError",
    "RecommendationConfigurationError",
    "RecommendationGenerationError",
]
