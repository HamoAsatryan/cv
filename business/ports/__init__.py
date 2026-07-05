"""
business.ports
--------------
The stable core of the Business Logic Layer: the business abstractions
(:class:`Rule`, :class:`RuleEngine`), their value objects (:class:`RuleContext`,
:class:`RuleMetadata`, :class:`RuleResult`, :class:`RuleEvaluation`), the
:class:`Severity` / :class:`RuleCategory` / :class:`AnalyticsRequirement`
enumerations, and the business error hierarchy.

This package depends only on the analytics *abstractions* (the analytics value
objects it evaluates over) and defines the seams that business-logic consumers —
a future Recommendation Engine / REST API (PLATFORM_ARCHITECTURE §1.5) — program
against. It contains no storage, database, dashboard, or backend code; the
dependency direction points inward.
"""

from __future__ import annotations

from business.ports.context import RuleContext
from business.ports.engine import RuleEngine
from business.ports.errors import (
    BusinessError,
    RuleConfigurationError,
    RuleEvaluationError,
)
from business.ports.models import (
    AnalyticsRequirement,
    RuleCategory,
    RuleEvaluation,
    RuleMetadata,
    RuleResult,
    Severity,
    worst_severity,
)
from business.ports.rule import Rule

__all__ = [
    "BusinessError",
    "RuleConfigurationError",
    "RuleEvaluationError",
    "Severity",
    "worst_severity",
    "RuleCategory",
    "AnalyticsRequirement",
    "RuleMetadata",
    "RuleResult",
    "RuleEvaluation",
    "RuleContext",
    "Rule",
    "RuleEngine",
]
