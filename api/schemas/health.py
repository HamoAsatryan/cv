"""
api/schemas/health.py
----------------------
Response schema for the ``GET /health`` endpoint.

Health is *inferred* from the platform's public surface — never by probing a
subsystem's internals. Storage and analytics health are derived from a minimal
dashboard snapshot (whose ``storage_status`` / ``analytics_status`` the platform
computes) or, when the dashboard is disabled, from the repository's own public
liveness probe.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class ComponentHealth(str, Enum):
    """Health of an individual platform component as seen by the API."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"


class OverallHealth(str, Enum):
    """Aggregate health of the API + platform."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class HealthSchema(BaseModel):
    """The ``GET /health`` response body."""

    model_config = ConfigDict(frozen=True)

    status: OverallHealth = Field(description="Aggregate health.")
    version: str = Field(description="API contract version.")
    api_version: str = Field(description="API contract version (explicit).")
    platform_version: str = Field(description="Underlying platform build version.")
    uptime_seconds: float = Field(description="Seconds since the API started.")
    platform_running: bool = Field(description="Whether the platform is running.")
    storage: ComponentHealth = Field(description="Storage subsystem health.")
    analytics: ComponentHealth = Field(description="Analytics subsystem health.")


class LivenessSchema(BaseModel):
    """
    The ``GET /live`` response body (Kubernetes-style liveness probe).

    Liveness reflects only that the process is up and serving; it never inspects
    a subsystem, so a downstream outage does not cause a restart loop. It always
    answers ``200``.
    """

    model_config = ConfigDict(frozen=True)

    status: str = Field(default="alive", description="Always 'alive'.")
    uptime_seconds: float = Field(description="Seconds since the API started.")


class ReadinessSchema(BaseModel):
    """
    The ``GET /ready`` response body (Kubernetes-style readiness probe).

    Readiness reflects whether the API can serve traffic right now: the platform
    is running and no core component is unavailable. The endpoint answers ``200``
    when :attr:`ready` is true and ``503`` when it is false, so an orchestrator
    can gate traffic without parsing the body.
    """

    model_config = ConfigDict(frozen=True)

    ready: bool = Field(description="Whether the API is ready to serve traffic.")
    platform_running: bool = Field(description="Whether the platform is running.")
    storage: ComponentHealth = Field(description="Storage subsystem health.")
    analytics: ComponentHealth = Field(description="Analytics subsystem health.")


__all__ = [
    "ComponentHealth",
    "OverallHealth",
    "HealthSchema",
    "LivenessSchema",
    "ReadinessSchema",
]
