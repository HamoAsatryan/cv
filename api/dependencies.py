"""
api/dependencies.py
-------------------
FastAPI dependency-injection providers.

Every request obtains the running :class:`~composition.RetailIntelligencePlatform`
and its subsystem abstractions through these providers — never through a module
global. The platform (and the API settings and start time) live on
``app.state``, populated by the lifespan in :mod:`api.factory`, so there is no
singleton and tests can inject their own platform.

The subsystem providers return the platform's *public abstractions*
(``Dashboard``, ``AnalyticsEngine``, ``RealtimeAnalytics``, ``RuleEngine``,
``RecommendationEngine``). A disabled or not-yet-started subsystem raises the
platform's own :class:`~composition.PlatformLifecycleError`, which the API maps
to ``503 Service Unavailable``.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import Depends, Request

from analytics import AnalyticsEngine, RealtimeAnalytics
from business import RuleEngine
from composition import PlatformLifecycleError, RetailIntelligencePlatform
from dashboard import Dashboard
from recommendation import RecommendationEngine

from api.config import ApiSettings

#: Attribute names used on ``app.state`` (single source of truth).
STATE_PLATFORM = "platform"
STATE_SETTINGS = "settings"
STATE_STARTED_MONOTONIC = "started_monotonic"


def get_settings(request: Request) -> ApiSettings:
    """Return the API settings stored on the application state."""
    settings = getattr(request.app.state, STATE_SETTINGS, None)
    if not isinstance(settings, ApiSettings):
        # Defensive: the lifespan always populates this.
        raise PlatformLifecycleError("API settings are not initialised")
    return settings


def get_uptime_seconds(request: Request) -> float:
    """Return seconds elapsed since the API started (monotonic)."""
    started = getattr(request.app.state, STATE_STARTED_MONOTONIC, None)
    if not isinstance(started, float):
        return 0.0
    return max(0.0, time.monotonic() - started)


def get_platform(request: Request) -> RetailIntelligencePlatform:
    """
    Return the running platform.

    Raises:
        PlatformLifecycleError: The platform is absent or not running (→ 503).
    """
    platform = getattr(request.app.state, STATE_PLATFORM, None)
    if not isinstance(platform, RetailIntelligencePlatform):
        raise PlatformLifecycleError("the platform is not initialised")
    if not platform.is_running:
        raise PlatformLifecycleError("the platform is not running")
    return platform


PlatformDep = Annotated[RetailIntelligencePlatform, Depends(get_platform)]


def get_dashboard(platform: PlatformDep) -> Dashboard:
    """Return the Dashboard abstraction (raises if disabled → 503)."""
    return platform.dashboard


def get_analytics(platform: PlatformDep) -> AnalyticsEngine:
    """Return the Analytics Engine façade (raises if disabled → 503)."""
    return platform.analytics


def get_realtime(platform: PlatformDep) -> RealtimeAnalytics:
    """Return the live realtime-analytics reader (raises if disabled → 503)."""
    return platform.realtime


def get_rule_engine(platform: PlatformDep) -> RuleEngine:
    """Return the Business Rule Engine (raises if disabled → 503)."""
    return platform.rule_engine


def get_recommendation_engine(platform: PlatformDep) -> RecommendationEngine:
    """Return the Recommendation Engine (raises if disabled → 503)."""
    return platform.recommendation_engine


SettingsDep = Annotated[ApiSettings, Depends(get_settings)]
UptimeDep = Annotated[float, Depends(get_uptime_seconds)]
DashboardDep = Annotated[Dashboard, Depends(get_dashboard)]
AnalyticsDep = Annotated[AnalyticsEngine, Depends(get_analytics)]
RealtimeDep = Annotated[RealtimeAnalytics, Depends(get_realtime)]
RuleEngineDep = Annotated[RuleEngine, Depends(get_rule_engine)]
RecommendationEngineDep = Annotated[
    RecommendationEngine, Depends(get_recommendation_engine)
]


__all__ = [
    "STATE_PLATFORM",
    "STATE_SETTINGS",
    "STATE_STARTED_MONOTONIC",
    "get_settings",
    "get_uptime_seconds",
    "get_platform",
    "get_dashboard",
    "get_analytics",
    "get_realtime",
    "get_rule_engine",
    "get_recommendation_engine",
    "PlatformDep",
    "SettingsDep",
    "UptimeDep",
    "DashboardDep",
    "AnalyticsDep",
    "RealtimeDep",
    "RuleEngineDep",
    "RecommendationEngineDep",
]
