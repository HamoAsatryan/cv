"""
business
--------
Public facade for the Business Logic Layer (PLATFORM_ARCHITECTURE §1.5 "Business
Logic Layer"; IMPLEMENTATION_PLAN_V2 Milestone 5).

The Business Logic Layer turns the Analytics Engine's read-only metrics into
operational decisions by evaluating **pluggable business rules** over them. It
is a Clean Architecture layer that reads **exclusively** through the analytics
abstractions (``ConversionAnalytics``, ``DwellTimeAnalytics``, ``ZoneAnalytics``
and — when a live event bus is wired — ``RealtimeAnalytics``): it never touches
an ``EventRepository``, a storage backend, a driver, or SQL; it never depends on
the Storage System or the Dashboard Layer; and it computes no metric of its own
(it *reuses* the analytics reports verbatim). The dependency direction points
inward, so the Business Logic Layer works unchanged against any storage backend
and neither the Storage System, the Analytics Engine, nor the Dashboard gains a
dependency on it.

Delivered here:

* the business *abstractions* — the ``Rule`` plug and the ``RuleEngine`` facade,
  expressed purely in domain terms (``AnalyticsWindow`` in, immutable
  ``RuleEvaluation`` out);
* the immutable *value objects* — ``RuleContext`` (the analytics bundle a rule
  reads), ``RuleResult`` (a finding), ``RuleEvaluation`` (a pass), ``RuleMetadata``
  (rule identity), and the ``Severity`` / ``RuleCategory`` /
  ``AnalyticsRequirement`` enumerations;
* the *rule engine* — ``BusinessRuleEngine``, a read-only, thread-safe evaluator
  that gathers only the analytics each enabled rule needs, runs the rules in a
  deterministic order, and returns immutable findings, with per-rule
  enable/disable and configuration injection;
* the built-in *rules* and their configs — suspicious activity, low / high
  conversion, queue congestion, excessive dwell time, zone overload, inactive
  zones, and a configurable threshold alert;
* the *configuration* — the backend-neutral, immutable ``RuleEngineConfig``;
* the *composition* helpers — ``build_default_rules``, ``build_rule_engine`` and
  ``build_rule_engine_from_analytics`` (over an ``AnalyticsEngine``), which
  return the ``RuleEngine`` abstraction;
* the business *error* hierarchy (``BusinessError`` and subclasses).

Consumers (a future Recommendation Engine / REST API) depend on the
``RuleEngine`` and ``Rule`` abstractions, never on the concrete
``BusinessRuleEngine``.
"""

from __future__ import annotations

from business.config import RuleEngineConfig
from business.factory import (
    build_default_rules,
    build_rule_engine,
    build_rule_engine_from_analytics,
)
from business.ports import (
    AnalyticsRequirement,
    BusinessError,
    Rule,
    RuleCategory,
    RuleConfigurationError,
    RuleContext,
    RuleEngine,
    RuleEvaluation,
    RuleEvaluationError,
    RuleMetadata,
    RuleResult,
    Severity,
    worst_severity,
)
from business.rule_engine import BusinessRuleEngine
from business.rules import (
    Comparison,
    ExcessiveDwellTimeConfig,
    ExcessiveDwellTimeRule,
    HighConversionConfig,
    HighConversionRule,
    InactiveZonesConfig,
    InactiveZonesRule,
    LowConversionConfig,
    LowConversionRule,
    Metric,
    QueueCongestionConfig,
    QueueCongestionRule,
    SuspiciousActivityConfig,
    SuspiciousActivityRule,
    ThresholdAlertConfig,
    ThresholdAlertRule,
    ZoneOverloadConfig,
    ZoneOverloadRule,
)

__all__ = [
    # Abstractions
    "Rule",
    "RuleEngine",
    # Value objects
    "RuleContext",
    "RuleResult",
    "RuleEvaluation",
    "RuleMetadata",
    "Severity",
    "worst_severity",
    "RuleCategory",
    "AnalyticsRequirement",
    # Engine + config
    "BusinessRuleEngine",
    "RuleEngineConfig",
    # Composition
    "build_default_rules",
    "build_rule_engine",
    "build_rule_engine_from_analytics",
    # Built-in rules + configs
    "SuspiciousActivityConfig",
    "SuspiciousActivityRule",
    "LowConversionConfig",
    "LowConversionRule",
    "HighConversionConfig",
    "HighConversionRule",
    "QueueCongestionConfig",
    "QueueCongestionRule",
    "ExcessiveDwellTimeConfig",
    "ExcessiveDwellTimeRule",
    "ZoneOverloadConfig",
    "ZoneOverloadRule",
    "InactiveZonesConfig",
    "InactiveZonesRule",
    "ThresholdAlertConfig",
    "ThresholdAlertRule",
    "Metric",
    "Comparison",
    # Errors
    "BusinessError",
    "RuleConfigurationError",
    "RuleEvaluationError",
]
