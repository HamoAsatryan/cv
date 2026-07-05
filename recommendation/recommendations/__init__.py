"""
recommendation.recommendations
-------------------------------
The platform's built-in, individually pluggable recommendation providers and
their per-provider configuration objects.

Each provider is a self-contained
:class:`~recommendation.ports.provider.RecommendationProvider` that reacts to one
or more of the Business Logic Layer's ``RuleResult`` findings (via a
:class:`~recommendation.ports.context.RecommendationContext`) and emits immutable
:class:`~recommendation.ports.models.Recommendation` objects. Every provider is:

* **pluggable** — registered with the engine independently of the others;
* **independently testable** — evaluable against a hand-built context with no
  engine, business, or analytics wiring;
* **configuration-driven** — each takes an immutable config object (priority,
  confidence, severity override, enabled flag) injected at construction.

Delivered providers:

* :class:`IncreaseStaffingProvider` — congested / overloaded zones (``STAFFING``);
* :class:`OpenAdditionalCheckoutProvider` — congested queues (``CHECKOUT``);
* :class:`InvestigateSuspiciousActivityProvider` — suspicious activity
  (``SECURITY``);
* :class:`OptimizeInactiveZonesProvider` — inactive zones (``LAYOUT``);
* :class:`ReduceExcessiveDwellTimeProvider` — excessive dwell time
  (``EXPERIENCE``);
* :class:`ImproveConversionProvider` — low conversion (``CONVERSION``);
* :class:`MonitorHighConversionProvider` — high-conversion anomaly
  (``MONITORING``);
* :class:`ThresholdRecommendationProvider` — a configurable, threshold-driven
  recommendation (``CUSTOM``).
"""

from __future__ import annotations

from recommendation.recommendations.improve_conversion import (
    ImproveConversionConfig,
    ImproveConversionProvider,
)
from recommendation.recommendations.increase_staffing import (
    IncreaseStaffingConfig,
    IncreaseStaffingProvider,
)
from recommendation.recommendations.investigate_suspicious_activity import (
    InvestigateSuspiciousActivityConfig,
    InvestigateSuspiciousActivityProvider,
)
from recommendation.recommendations.monitor_high_conversion import (
    MonitorHighConversionConfig,
    MonitorHighConversionProvider,
)
from recommendation.recommendations.open_additional_checkout import (
    OpenAdditionalCheckoutConfig,
    OpenAdditionalCheckoutProvider,
)
from recommendation.recommendations.optimize_inactive_zones import (
    OptimizeInactiveZonesConfig,
    OptimizeInactiveZonesProvider,
)
from recommendation.recommendations.reduce_excessive_dwell_time import (
    ReduceExcessiveDwellTimeConfig,
    ReduceExcessiveDwellTimeProvider,
)
from recommendation.recommendations.threshold_recommendation import (
    ThresholdRecommendationConfig,
    ThresholdRecommendationProvider,
)

__all__ = [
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
]
