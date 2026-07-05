"""
business.rules
--------------
The platform's built-in, individually pluggable business rules and their
per-rule configuration objects.

Each rule is a self-contained :class:`~business.ports.rule.Rule` subclass that
reads the Analytics Engine's read-only reports (via a
:class:`~business.ports.context.RuleContext`) and emits immutable
:class:`~business.ports.models.RuleResult` findings. Every rule is:

* **pluggable** — registered with the engine independently of the others;
* **independently testable** — evaluable against a hand-built context with no
  engine, storage, or analytics wiring;
* **configuration-driven** — each takes an immutable config object (thresholds,
  severity, enabled flag) injected at construction.

Delivered rules:

* :class:`SuspiciousActivityRule` — implausible purchase / visitor ratio
  (``SECURITY``);
* :class:`LowConversionRule` — unusually low conversion (``CONVERSION``);
* :class:`HighConversionRule` — unusually high but plausible conversion
  (``CONVERSION``);
* :class:`QueueCongestionRule` — congested queue / checkout zones
  (``OPERATIONS``);
* :class:`ExcessiveDwellTimeRule` — average / tail-percentile dwell too long
  (``EXPERIENCE``);
* :class:`ZoneOverloadRule` — a zone absorbing a disproportionate share of
  activity (``CAPACITY``);
* :class:`InactiveZonesRule` — expected zones with no activity (``OPERATIONS``);
* :class:`ThresholdAlertRule` — a configurable metric / comparison / threshold
  alert (``CUSTOM``).
"""

from __future__ import annotations

from business.rules.excessive_dwell_time import (
    ExcessiveDwellTimeConfig,
    ExcessiveDwellTimeRule,
)
from business.rules.high_conversion import (
    HighConversionConfig,
    HighConversionRule,
)
from business.rules.inactive_zones import (
    InactiveZonesConfig,
    InactiveZonesRule,
)
from business.rules.low_conversion import (
    LowConversionConfig,
    LowConversionRule,
)
from business.rules.queue_congestion import (
    DEFAULT_QUEUE_ZONES,
    QueueCongestionConfig,
    QueueCongestionRule,
)
from business.rules.suspicious_activity import (
    SuspiciousActivityConfig,
    SuspiciousActivityRule,
)
from business.rules.threshold_alert import (
    Comparison,
    Metric,
    ThresholdAlertConfig,
    ThresholdAlertRule,
)
from business.rules.zone_overload import (
    ZoneOverloadConfig,
    ZoneOverloadRule,
)

__all__ = [
    "SuspiciousActivityConfig",
    "SuspiciousActivityRule",
    "LowConversionConfig",
    "LowConversionRule",
    "HighConversionConfig",
    "HighConversionRule",
    "QueueCongestionConfig",
    "QueueCongestionRule",
    "DEFAULT_QUEUE_ZONES",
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
]
