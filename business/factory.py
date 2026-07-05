"""
business/factory.py
--------------------
Composition helpers for the Business Logic Layer.

This is the single place that turns the Analytics Engine into a wired,
ready-to-use rule engine, while every caller keeps depending only on the
``RuleEngine`` abstraction (Dependency Inversion). Nothing here leaks a concrete
implementation to the caller: the builders return the ``RuleEngine`` abstraction,
never ``BusinessRuleEngine``.

Three entry points are provided:

* :func:`build_default_rules` — construct the ordered built-in rule set from a
  :class:`RuleEngineConfig` (deterministic order).
* :func:`build_rule_engine` — the explicit case: hand it the individual
  analytics abstractions and a config; it builds the default rules and wires the
  engine.
* :func:`build_rule_engine_from_analytics` — the common case: hand it the
  ``AnalyticsEngine`` façade (and, optionally, a live ``RealtimeAnalytics``); it
  extracts the analytics abstractions and wires the engine.

Every entry point consumes analytics purely through its public abstractions; the
Business Logic Layer never sees an ``EventRepository``, a storage backend, SQL,
or the Dashboard Layer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from analytics import (
    AnalyticsEngine,
    ConversionAnalytics,
    DwellTimeAnalytics,
    RealtimeAnalytics,
    ZoneAnalytics,
)

from business.config import RuleEngineConfig
from business.ports.engine import RuleEngine
from business.ports.errors import RuleConfigurationError
from business.ports.rule import Rule
from business.rule_engine import BusinessRuleEngine
from business.rules import (
    ExcessiveDwellTimeRule,
    HighConversionRule,
    InactiveZonesRule,
    LowConversionRule,
    QueueCongestionRule,
    SuspiciousActivityRule,
    ThresholdAlertRule,
    ZoneOverloadRule,
)


def build_default_rules(
    config: Optional[RuleEngineConfig] = None,
) -> tuple[Rule, ...]:
    """
    Build the ordered built-in rule set from ``config``.

    The order is fixed and deterministic (security first, then conversion,
    operations, experience, capacity, and finally the configured threshold
    alerts), so an engine built from it evaluates rules in a stable order.

    Args:
        config: The engine configuration supplying each rule's config. Defaults
            to an all-defaults :class:`RuleEngineConfig`.

    Returns:
        The rules, in deterministic execution order.
    """
    config = config if config is not None else RuleEngineConfig()
    rules: list[Rule] = [
        SuspiciousActivityRule(config.suspicious_activity),
        LowConversionRule(config.low_conversion),
        HighConversionRule(config.high_conversion),
        QueueCongestionRule(config.queue_congestion),
        ExcessiveDwellTimeRule(config.excessive_dwell_time),
        ZoneOverloadRule(config.zone_overload),
        InactiveZonesRule(config.inactive_zones),
    ]
    rules.extend(
        ThresholdAlertRule(alert) for alert in config.threshold_alerts
    )
    return tuple(rules)


def build_rule_engine(
    *,
    conversion: ConversionAnalytics,
    dwell_time: DwellTimeAnalytics,
    zone: ZoneAnalytics,
    realtime: Optional[RealtimeAnalytics] = None,
    config: Optional[RuleEngineConfig] = None,
    clock: Optional[Callable[[], datetime]] = None,
) -> RuleEngine:
    """
    Build a :class:`RuleEngine` from the individual analytics abstractions.

    Use this when the composition root holds the analytics readers directly
    rather than the :class:`AnalyticsEngine` façade.

    Args:
        conversion: The conversion-rate analytics reader (abstraction).
        dwell_time: The dwell-time analytics reader (abstraction).
        zone: The per-zone analytics reader (abstraction).
        realtime: Optional live analytics engine (abstraction). When ``None``,
            rules that require the realtime snapshot are skipped.
        config: Engine configuration (per-rule configs + behaviour). Defaults to
            an all-defaults :class:`RuleEngineConfig`.
        clock: A timezone-aware UTC ``datetime`` source used to stamp each
            evaluation. Defaults to ``datetime.now(timezone.utc)``.

    Returns:
        A ready-to-use ``RuleEngine`` (the abstraction). The concrete
        implementation is an internal detail the caller never names.

    Raises:
        RuleConfigurationError: A collaborator is missing / of the wrong type or
            the rule wiring is invalid.
    """
    config = config if config is not None else RuleEngineConfig()
    return BusinessRuleEngine(
        build_default_rules(config),
        conversion=conversion,
        dwell_time=dwell_time,
        zone=zone,
        realtime=realtime,
        tolerate_partial_failures=config.tolerate_partial_failures,
        clock=clock,
    )


def build_rule_engine_from_analytics(
    engine: AnalyticsEngine,
    *,
    realtime: Optional[RealtimeAnalytics] = None,
    config: Optional[RuleEngineConfig] = None,
    clock: Optional[Callable[[], datetime]] = None,
) -> RuleEngine:
    """
    Build a :class:`RuleEngine` over an :class:`AnalyticsEngine`.

    The engine's already-wired analytics abstractions (``conversion``,
    ``dwell_time``, ``zone``) are extracted and handed to the rule engine, so the
    rules read exactly what the batch analytics readers read — no duplicated
    calculations, no storage access.

    Args:
        engine: The Analytics Engine façade to evaluate rules over.
        realtime: Optional live analytics engine (built via
            ``engine.realtime(bus)`` at the composition root) powering the
            realtime-dependent rules. When ``None``, those rules are skipped.
        config: Engine configuration. Defaults to an all-defaults
            :class:`RuleEngineConfig`.
        clock: A timezone-aware UTC ``datetime`` source. Defaults to
            ``datetime.now(timezone.utc)``.

    Returns:
        A ready-to-use ``RuleEngine`` (the abstraction).

    Raises:
        RuleConfigurationError: ``engine`` is not an ``AnalyticsEngine`` or the
            wiring is otherwise invalid.
    """
    if not isinstance(engine, AnalyticsEngine):
        raise RuleConfigurationError("engine must be an AnalyticsEngine")
    return build_rule_engine(
        conversion=engine.conversion,
        dwell_time=engine.dwell_time,
        zone=engine.zone,
        realtime=realtime,
        config=config,
        clock=clock,
    )


__all__ = [
    "build_default_rules",
    "build_rule_engine",
    "build_rule_engine_from_analytics",
]
