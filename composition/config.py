"""
composition/config.py
----------------------
The composition root's single, declarative configuration model.

:class:`PlatformConfig` is a backend-neutral, immutable value object describing
*which* subsystems to wire and *how* to configure each one. It is the one place
dependency injection is parameterised, so enabling / disabling a subsystem or
retuning a backend is a configuration change, never a code change (Open/Closed).

The model does two things and nothing else:

* it bundles each subsystem's own public configuration object (``StorageConfig``,
  ``DashboardConfig``, ``RuleEngineConfig``, ``RecommendationEngineConfig``) plus
  the storage-bridge tuning the composition root needs to wire storage to the
  bus; and
* it validates the *subsystem dependency graph* at construction time, so an
  impossible wiring (analytics without storage, a dashboard without analytics)
  is rejected up front rather than half-way through startup.

It contains no business logic, computes no analytics, and constructs no
subsystem — it only *describes* the intended composition.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from business import RuleEngineConfig
from dashboard import DashboardConfig
from recommendation import RecommendationEngineConfig
from storage import BridgeMode, StorageConfig

from composition.errors import PlatformConfigurationError


@dataclass(frozen=True, slots=True)
class SubsystemToggles:
    """
    Which optional subsystems the composition root should wire.

    The event bus is always constructed (it is the backbone every other
    subsystem attaches to) and so has no toggle. Every other subsystem can be
    switched off, subject to the dependency graph enforced by
    :meth:`PlatformConfig.__post_init__`:

    * ``analytics`` requires ``storage`` (it reads the persisted events);
    * ``realtime`` requires ``analytics`` (it is an analytics reader over the bus);
    * ``dashboard`` requires ``analytics`` (it aggregates analytics reports);
    * ``business`` requires ``analytics`` (it evaluates rules over analytics);
    * ``recommendation`` requires ``business`` (it transforms a rule evaluation).

    Attributes:
        storage: Wire the Storage System (repository + persistence bridge).
        analytics: Wire the Analytics Engine over the repository.
        realtime: Attach a live realtime-analytics reader to the bus.
        dashboard: Wire the Dashboard aggregator over analytics.
        business: Wire the Business Rule Engine over analytics.
        recommendation: Wire the Recommendation Engine over the rule evaluation.
    """

    storage: bool = True
    analytics: bool = True
    realtime: bool = False
    dashboard: bool = True
    business: bool = True
    recommendation: bool = True


@dataclass(frozen=True, slots=True)
class PlatformConfig:
    """
    Immutable description of the whole platform composition.

    Attributes:
        toggles: Which subsystems to wire (see :class:`SubsystemToggles`).
        storage: Storage configuration (backend, serializer, options). ``None``
            uses the storage system's default (SQLite + JSON at ``events.db``).
        dashboard: Dashboard configuration. ``None`` uses the dashboard
            defaults.
        rules: Business rule-engine configuration. ``None`` uses the rule-engine
            defaults.
        recommendations: Recommendation-engine configuration. ``None`` uses the
            recommendation defaults.
        bridge_mode: How the persistence bridge writes forwarded events
            (batched by default).
        bridge_batch_size: Max events per flush in batched mode.
        bridge_flush_interval_s: Max seconds a buffered event waits before a
            flush; also bounds shutdown latency.
        realtime_bootstrap: When ``True`` and realtime is enabled, seed the live
            state from the repository's history at startup (a "warm" start).

    Raises:
        PlatformConfigurationError: A subsystem is enabled without a dependency
            it requires, or a bridge tuning value is invalid.
    """

    toggles: SubsystemToggles = field(default_factory=SubsystemToggles)
    storage: Optional[StorageConfig] = None
    dashboard: Optional[DashboardConfig] = None
    rules: Optional[RuleEngineConfig] = None
    recommendations: Optional[RecommendationEngineConfig] = None
    bridge_mode: BridgeMode = BridgeMode.BATCHED
    bridge_batch_size: int = 100
    bridge_flush_interval_s: float = 0.5
    realtime_bootstrap: bool = False

    def __post_init__(self) -> None:
        toggles = self.toggles
        if not isinstance(toggles, SubsystemToggles):
            raise PlatformConfigurationError(
                "toggles must be a SubsystemToggles"
            )

        # Dependency graph: an enabled subsystem needs its inputs enabled too.
        if toggles.analytics and not toggles.storage:
            raise PlatformConfigurationError(
                "analytics requires storage: enable storage or disable analytics"
            )
        for name in ("realtime", "dashboard", "business"):
            if getattr(toggles, name) and not toggles.analytics:
                raise PlatformConfigurationError(
                    f"{name} requires analytics: enable analytics or disable "
                    f"{name}"
                )
        if toggles.recommendation and not toggles.business:
            raise PlatformConfigurationError(
                "recommendation requires business: enable business or disable "
                "recommendation"
            )

        if not isinstance(self.bridge_mode, BridgeMode):
            raise PlatformConfigurationError(
                "bridge_mode must be a BridgeMode"
            )
        if self.bridge_batch_size < 1:
            raise PlatformConfigurationError(
                "bridge_batch_size must be >= 1"
            )
        if self.bridge_flush_interval_s <= 0:
            raise PlatformConfigurationError(
                "bridge_flush_interval_s must be positive"
            )


__all__ = ["SubsystemToggles", "PlatformConfig"]
