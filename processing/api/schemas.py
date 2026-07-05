"""
processing/api/schemas.py
-------------------------
Request/response schemas for the processing endpoints.

These Pydantic v2 models are the wire representation of the framework-free
:mod:`processing.domain` value objects. Each response schema carries a
``from_domain`` adapter that projects a domain object onto its JSON shape
verbatim; the API mutates or recomputes nothing.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from processing.domain import (
    HealthState,
    ProcessingHealth,
    ProcessingJob,
    ProcessingProfile,
    ProcessingSession,
    ProcessingState,
    ProfileName,
)
from processing.service import ProcessingStatus


class ProcessingProfileSchema(BaseModel):
    """Wire representation of a :class:`~processing.domain.ProcessingProfile`."""

    model_config = ConfigDict(frozen=True)

    name: ProfileName = Field(description="The named profile.")
    target_fps: int = Field(
        default=25, ge=0, description="Target FPS (0 = as fast as the source)."
    )
    detection_interval: int = Field(
        default=1, gt=0, description="Run the detector every n-th frame."
    )
    max_queue_size: int = Field(
        default=16, gt=0, description="Inter-stage buffering bound."
    )
    batch_size: int = Field(
        default=1, gt=0, description="Frames grouped by a batch runtime."
    )
    continuous: bool = Field(
        default=True, description="Unbounded live stream (vs a finite batch)."
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Free-form annotations."
    )

    @classmethod
    def from_domain(cls, profile: ProcessingProfile) -> "ProcessingProfileSchema":
        """Project a domain :class:`ProcessingProfile`."""
        return cls(
            name=profile.name,
            target_fps=profile.target_fps,
            detection_interval=profile.detection_interval,
            max_queue_size=profile.max_queue_size,
            batch_size=profile.batch_size,
            continuous=profile.continuous,
            metadata=dict(profile.metadata),
        )

    def to_domain(self) -> ProcessingProfile:
        """Build a domain :class:`ProcessingProfile`."""
        return ProcessingProfile(
            name=self.name,
            target_fps=self.target_fps,
            detection_interval=self.detection_interval,
            max_queue_size=self.max_queue_size,
            batch_size=self.batch_size,
            continuous=self.continuous,
            metadata=dict(self.metadata),
        )


class ProcessingJobResponse(BaseModel):
    """The public projection of a :class:`~processing.domain.ProcessingJob`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    camera_id: UUID
    project_id: UUID
    name: str
    profile: ProcessingProfileSchema
    state: ProcessingState
    is_active: bool
    event_source: str
    last_error: str | None
    last_started_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, job: ProcessingJob) -> "ProcessingJobResponse":
        """Project a domain :class:`ProcessingJob`."""
        return cls(
            id=job.job_id,
            camera_id=job.camera_id,
            project_id=job.project_id,
            name=job.name,
            profile=ProcessingProfileSchema.from_domain(job.profile),
            state=job.state,
            is_active=job.is_active,
            event_source=job.event_source,
            last_error=job.last_error,
            last_started_at=job.last_started_at,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )


class ProcessingSessionSchema(BaseModel):
    """The public projection of a :class:`~processing.domain.ProcessingSession`."""

    model_config = ConfigDict(frozen=True)

    session_id: UUID
    state: ProcessingState
    started_at: datetime | None
    frames_processed: int
    events_published: int
    last_frame_at: datetime | None
    last_error: str | None

    @classmethod
    def from_domain(cls, session: ProcessingSession) -> "ProcessingSessionSchema":
        """Project a domain :class:`ProcessingSession`."""
        return cls(
            session_id=session.session_id,
            state=session.state,
            started_at=session.started_at,
            frames_processed=session.frames_processed,
            events_published=session.events_published,
            last_frame_at=session.last_frame_at,
            last_error=session.last_error,
        )


class ProcessingHealthSchema(BaseModel):
    """The public projection of a :class:`~processing.domain.ProcessingHealth`."""

    model_config = ConfigDict(frozen=True)

    job_id: UUID
    state: ProcessingState
    health: HealthState
    is_healthy: bool
    detail: str
    checked_at: datetime
    frames_processed: int
    events_published: int
    last_error: str | None

    @classmethod
    def from_domain(cls, health: ProcessingHealth) -> "ProcessingHealthSchema":
        """Project a domain :class:`ProcessingHealth`."""
        return cls(
            job_id=health.job_id,
            state=health.state,
            health=health.health,
            is_healthy=health.is_healthy,
            detail=health.detail,
            checked_at=health.checked_at,
            frames_processed=health.frames_processed,
            events_published=health.events_published,
            last_error=health.last_error,
        )


class ProcessingStatusResponse(BaseModel):
    """
    The public projection of a :class:`~processing.service.ProcessingStatus`.

    Fuses the persisted job, the engine's live session (``None`` when the job is
    not live), the derived health, and the ``effective_state`` (the live state
    when a run exists, otherwise the persisted state).
    """

    model_config = ConfigDict(frozen=True)

    job: ProcessingJobResponse
    session: ProcessingSessionSchema | None
    health: ProcessingHealthSchema
    effective_state: ProcessingState

    @classmethod
    def from_domain(cls, status: ProcessingStatus) -> "ProcessingStatusResponse":
        """Project a service :class:`ProcessingStatus`."""
        return cls(
            job=ProcessingJobResponse.from_domain(status.job),
            session=(
                ProcessingSessionSchema.from_domain(status.session)
                if status.session is not None
                else None
            ),
            health=ProcessingHealthSchema.from_domain(status.health),
            effective_state=status.effective_state,
        )


class CreateProcessingJobRequest(BaseModel):
    """
    Body for ``POST /processing/jobs``.

    Supply either a named ``profile`` (its preset is used) or a fully-specified
    ``profile_settings`` object for complete control. When both are given,
    ``profile_settings`` wins.
    """

    model_config = ConfigDict(frozen=True)

    camera_id: UUID = Field(description="The camera this job processes.")
    name: str = Field(min_length=1, max_length=255, description="Display name.")
    profile: ProfileName = Field(
        default=ProfileName.REALTIME, description="The named processing profile."
    )
    profile_settings: ProcessingProfileSchema | None = Field(
        default=None,
        description="Optional fully-specified profile (overrides the preset).",
    )

    def resolve_profile(self) -> ProcessingProfile:
        """Return the domain profile this request selects."""
        if self.profile_settings is not None:
            return self.profile_settings.to_domain()
        return ProcessingProfile.for_name(self.profile)


__all__ = [
    "ProcessingProfileSchema",
    "ProcessingJobResponse",
    "ProcessingSessionSchema",
    "ProcessingHealthSchema",
    "ProcessingStatusResponse",
    "CreateProcessingJobRequest",
]
