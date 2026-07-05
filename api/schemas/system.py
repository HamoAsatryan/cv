"""
api/schemas/system.py
---------------------
Response schemas for the System endpoints (``/system/info`` and
``/system/status``).

These project the platform's *public* configuration and lifecycle state — the
enabled-subsystem toggles and the running flag — onto JSON. The API reads them
through :class:`~composition.RetailIntelligencePlatform`'s public accessors; it
never inspects a subsystem's internals.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class SubsystemToggleSchema(BaseModel):
    """Which optional subsystems the platform was composed with."""

    model_config = ConfigDict(frozen=True)

    storage: bool
    analytics: bool
    realtime: bool
    dashboard: bool
    business: bool
    recommendation: bool


class SystemInfoSchema(BaseModel):
    """Static description of the API + platform build (``/system/info``)."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(description="Human-readable API name.")
    description: str = Field(description="API description.")
    api_version: str = Field(description="API contract version.")
    platform_version: str = Field(description="Underlying platform build version.")
    subsystems: SubsystemToggleSchema = Field(
        description="Enabled/disabled subsystem composition."
    )


class SystemStatusSchema(BaseModel):
    """Live lifecycle state of the platform (``/system/status``)."""

    model_config = ConfigDict(frozen=True)

    platform_running: bool = Field(description="Whether the platform is running.")
    uptime_seconds: float = Field(description="Seconds since the API started.")
    subsystems: SubsystemToggleSchema = Field(
        description="Enabled/disabled subsystem composition."
    )


__all__ = [
    "SubsystemToggleSchema",
    "SystemInfoSchema",
    "SystemStatusSchema",
]
