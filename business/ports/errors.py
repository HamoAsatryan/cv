"""
business/ports/errors.py
-------------------------
Domain-level business-logic exception hierarchy.

The Business Logic Layer (PLATFORM_ARCHITECTURE §1.5 "Business Logic Layer";
IMPLEMENTATION_PLAN_V2 Milestone 5) evaluates retail rules over the Analytics
Engine's read-only outputs. It reads **exclusively** through the analytics
abstractions (``ConversionAnalytics`` / ``DwellTimeAnalytics`` /
``ZoneAnalytics`` / ``RealtimeAnalytics``); it never touches an
``EventRepository``, a storage backend, a driver, SQL, or the Dashboard Layer.

Analytics failures surface as ``analytics.ports.errors.AnalyticsError``; the
Business Logic Layer translates those at its boundary into this hierarchy so
that consumers of business rules (a future Recommendation Engine / REST API)
depend on *business* errors, never on analytics/storage/driver errors. This
mirrors the way the Analytics Engine translates storage errors into its own
domain hierarchy (see ``analytics.ports.errors``) and keeps the dependency
direction pointing inward.

Hierarchy::

    BusinessError                  (base — all business-logic failures)
    ├── RuleConfigurationError     (invalid rule wiring / configuration)
    └── RuleEvaluationError        (gathering analytics / evaluating a rule failed)
"""

from __future__ import annotations


class BusinessError(Exception):
    """Base class for every failure raised by the Business Logic Layer."""


class RuleConfigurationError(BusinessError):
    """
    Invalid or unusable rule / engine configuration or wiring.

    Raised when the engine is constructed with a missing collaborator, a
    collaborator that is not the expected analytics abstraction, a duplicate or
    empty ``rule_id``, an invalid threshold, or when a caller references a rule
    that is not registered. It is a ``BusinessError`` so a composition root can
    catch every business-logic failure with one ``except``.
    """


class RuleEvaluationError(BusinessError):
    """
    Evaluating the business rules failed.

    Raised when gathering the analytics a rule requires fails (an underlying
    analytics reader raised an ``AnalyticsError``, for example a
    ``DataAccessError`` while reading events through the repository) and the
    engine is configured to fail rather than degrade gracefully, or when a rule
    is asked for an analytics report that was not gathered for it. The original
    analytics error is preserved as the ``__cause__`` so callers can inspect it
    without importing the analytics or storage error types.
    """


__all__ = [
    "BusinessError",
    "RuleConfigurationError",
    "RuleEvaluationError",
]
