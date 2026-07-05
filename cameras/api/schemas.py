"""
cameras/api/schemas.py
----------------------
Request/response schemas for the camera endpoints.

These Pydantic v2 models are the wire representation of the framework-free
:mod:`cameras.domain` value objects. Each response schema carries a
``from_domain`` adapter that projects a domain object onto its JSON shape
verbatim; the API mutates or recomputes nothing.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from cameras.domain import (
    Camera,
    CameraHealth,
    CameraSettings,
    CameraStatus,
    CameraType,
    HealthState,
    ReconnectPolicy,
    Resolution,
)


class ResolutionSchema(BaseModel):
    """Wire representation of a :class:`~cameras.domain.Resolution`."""

    model_config = ConfigDict(frozen=True)

    width: int = Field(gt=0, description="Frame width in pixels.")
    height: int = Field(gt=0, description="Frame height in pixels.")

    @classmethod
    def from_domain(cls, resolution: Resolution) -> "ResolutionSchema":
        """Project a domain :class:`Resolution`."""
        return cls(width=resolution.width, height=resolution.height)

    def to_domain(self) -> Resolution:
        """Build a domain :class:`Resolution`."""
        return Resolution(width=self.width, height=self.height)


class ReconnectPolicySchema(BaseModel):
    """Wire representation of a :class:`~cameras.domain.ReconnectPolicy`."""

    model_config = ConfigDict(frozen=True)

    enabled: bool = Field(default=True, description="Attempt reconnection.")
    max_retries: int = Field(
        default=3, ge=0, description="Max attempts (0 = unlimited)."
    )
    backoff_seconds: float = Field(
        default=2.0, gt=0, description="Delay between attempts, in seconds."
    )

    @classmethod
    def from_domain(cls, policy: ReconnectPolicy) -> "ReconnectPolicySchema":
        """Project a domain :class:`ReconnectPolicy`."""
        return cls(
            enabled=policy.enabled,
            max_retries=policy.max_retries,
            backoff_seconds=policy.backoff_seconds,
        )

    def to_domain(self) -> ReconnectPolicy:
        """Build a domain :class:`ReconnectPolicy`."""
        return ReconnectPolicy(
            enabled=self.enabled,
            max_retries=self.max_retries,
            backoff_seconds=self.backoff_seconds,
        )


class CameraSettingsSchema(BaseModel):
    """Wire representation of :class:`~cameras.domain.CameraSettings`."""

    model_config = ConfigDict(frozen=True)

    resolution: ResolutionSchema = Field(
        default_factory=lambda: ResolutionSchema(width=1920, height=1080),
        description="Capture resolution.",
    )
    fps: int = Field(default=25, gt=0, description="Target frames per second.")
    reconnect: ReconnectPolicySchema = Field(
        default_factory=ReconnectPolicySchema,
        description="Reconnect policy for dropped streams.",
    )
    timeout_seconds: float = Field(
        default=10.0, gt=0, description="Connection/read timeout, in seconds."
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Free-form annotations."
    )

    @classmethod
    def from_domain(cls, settings: CameraSettings) -> "CameraSettingsSchema":
        """Project a domain :class:`CameraSettings`."""
        return cls(
            resolution=ResolutionSchema.from_domain(settings.resolution),
            fps=settings.fps,
            reconnect=ReconnectPolicySchema.from_domain(settings.reconnect),
            timeout_seconds=settings.timeout_seconds,
            metadata=dict(settings.metadata),
        )

    def to_domain(self) -> CameraSettings:
        """Build a domain :class:`CameraSettings`."""
        return CameraSettings(
            resolution=self.resolution.to_domain(),
            fps=self.fps,
            reconnect=self.reconnect.to_domain(),
            timeout_seconds=self.timeout_seconds,
            metadata=dict(self.metadata),
        )


class CameraResponse(BaseModel):
    """The public projection of a :class:`~cameras.domain.Camera`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    project_id: UUID
    name: str
    stream_url: str
    type: CameraType
    status: CameraStatus
    is_enabled: bool
    event_source: str
    settings: CameraSettingsSchema
    last_error: str | None
    last_started_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, camera: Camera) -> "CameraResponse":
        """Project a domain :class:`Camera`."""
        return cls(
            id=camera.camera_id,
            project_id=camera.project_id,
            name=camera.name,
            stream_url=camera.stream_url,
            type=camera.type,
            status=camera.status,
            is_enabled=camera.is_enabled,
            event_source=camera.event_source,
            settings=CameraSettingsSchema.from_domain(camera.settings),
            last_error=camera.last_error,
            last_started_at=camera.last_started_at,
            created_at=camera.created_at,
            updated_at=camera.updated_at,
        )


class CameraHealthResponse(BaseModel):
    """The public projection of a :class:`~cameras.domain.CameraHealth`."""

    model_config = ConfigDict(frozen=True)

    camera_id: UUID
    status: CameraStatus
    state: HealthState
    is_healthy: bool
    detail: str
    checked_at: datetime
    last_started_at: datetime | None
    last_error: str | None

    @classmethod
    def from_domain(cls, health: CameraHealth) -> "CameraHealthResponse":
        """Project a domain :class:`CameraHealth`."""
        return cls(
            camera_id=health.camera_id,
            status=health.status,
            state=health.state,
            is_healthy=health.is_healthy,
            detail=health.detail,
            checked_at=health.checked_at,
            last_started_at=health.last_started_at,
            last_error=health.last_error,
        )


class CreateCameraRequest(BaseModel):
    """Body for ``POST /cameras``."""

    model_config = ConfigDict(frozen=True)

    project_id: UUID = Field(description="The owning project.")
    name: str = Field(min_length=1, max_length=255, description="Display name.")
    stream_url: str = Field(
        min_length=1, max_length=2048, description="Source URL/path/index."
    )
    type: CameraType = Field(description="The kind of video source.")
    settings: CameraSettingsSchema | None = Field(
        default=None, description="Optional tuning settings (sensible defaults)."
    )
    enabled: bool = Field(
        default=True, description="Whether to create the camera enabled."
    )


class UpdateCameraRequest(BaseModel):
    """
    Body for ``PATCH /cameras/{id}``.

    Every field is optional; only the supplied fields are changed. Toggling
    ``enabled`` drives the enable/disable lifecycle transition.
    """

    model_config = ConfigDict(frozen=True)

    name: str | None = Field(
        default=None, min_length=1, max_length=255, description="New display name."
    )
    stream_url: str | None = Field(
        default=None, min_length=1, max_length=2048, description="New source."
    )
    type: CameraType | None = Field(default=None, description="New source type.")
    settings: CameraSettingsSchema | None = Field(
        default=None, description="Replacement tuning settings."
    )
    enabled: bool | None = Field(
        default=None, description="Enable (true) or disable (false) the camera."
    )


__all__ = [
    "ResolutionSchema",
    "ReconnectPolicySchema",
    "CameraSettingsSchema",
    "CameraResponse",
    "CameraHealthResponse",
    "CreateCameraRequest",
    "UpdateCameraRequest",
]
