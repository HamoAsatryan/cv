"""
zones/api/schemas.py
--------------------
Request/response schemas for the zone endpoints.

These Pydantic v2 models are the wire representation of the framework-free
:mod:`zones.domain` value objects. Each response schema carries a ``from_domain``
adapter that projects a domain object onto its JSON shape verbatim; the API
mutates or recomputes nothing. Geometry validity is enforced by the domain value
objects (a bad polygon raises ``ValueError`` → ``422``), not duplicated here.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from zones.domain import (
    Zone,
    ZonePoint,
    ZonePolygon,
    ZoneSettings,
    ZoneShape,
    ZoneStatus,
    ZoneType,
)


class ZonePointSchema(BaseModel):
    """Wire representation of a :class:`~zones.domain.ZonePoint`."""

    model_config = ConfigDict(frozen=True)

    x: float = Field(ge=0, description="Horizontal coordinate (>= 0).")
    y: float = Field(ge=0, description="Vertical coordinate (>= 0).")

    @classmethod
    def from_domain(cls, point: ZonePoint) -> "ZonePointSchema":
        """Project a domain :class:`ZonePoint`."""
        return cls(x=point.x, y=point.y)

    def to_domain(self) -> ZonePoint:
        """Build a domain :class:`ZonePoint`."""
        return ZonePoint(x=self.x, y=self.y)


class ZoneSettingsSchema(BaseModel):
    """Wire representation of :class:`~zones.domain.ZoneSettings`."""

    model_config = ConfigDict(frozen=True)

    color: str | None = Field(
        default=None, description="Optional display colour hint (e.g. '#FF8800')."
    )
    priority: int = Field(
        default=0, ge=0, description="Overlap ordering hint (higher wins)."
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict, description="Free-form annotations."
    )

    @classmethod
    def from_domain(cls, settings: ZoneSettings) -> "ZoneSettingsSchema":
        """Project a domain :class:`ZoneSettings`."""
        return cls(
            color=settings.color,
            priority=settings.priority,
            metadata=dict(settings.metadata),
        )

    def to_domain(self) -> ZoneSettings:
        """Build a domain :class:`ZoneSettings`."""
        return ZoneSettings(
            color=self.color,
            priority=self.priority,
            metadata=dict(self.metadata),
        )


class ZoneResponse(BaseModel):
    """The public projection of a :class:`~zones.domain.Zone`."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    camera_id: UUID
    name: str
    type: ZoneType
    shape: ZoneShape
    status: ZoneStatus
    is_enabled: bool
    zone_ref: str
    polygon: list[ZonePointSchema]
    settings: ZoneSettingsSchema
    area: float
    center: ZonePointSchema
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(cls, zone: Zone) -> "ZoneResponse":
        """Project a domain :class:`Zone` (including derived geometry)."""
        return cls(
            id=zone.zone_id,
            camera_id=zone.camera_id,
            name=zone.name,
            type=zone.type,
            shape=zone.shape,
            status=zone.status,
            is_enabled=zone.is_enabled,
            zone_ref=zone.zone_ref,
            polygon=[ZonePointSchema.from_domain(p) for p in zone.polygon.points],
            settings=ZoneSettingsSchema.from_domain(zone.settings),
            area=zone.area(),
            center=ZonePointSchema.from_domain(zone.center()),
            created_at=zone.created_at,
            updated_at=zone.updated_at,
        )


def _polygon_to_domain(points: list[ZonePointSchema]) -> ZonePolygon:
    """Build a validated domain polygon from wire points."""
    return ZonePolygon(p.to_domain() for p in points)


class CreateZoneRequest(BaseModel):
    """Body for ``POST /zones``."""

    model_config = ConfigDict(frozen=True)

    camera_id: UUID = Field(description="The owning camera.")
    name: str = Field(min_length=1, max_length=255, description="Display name.")
    type: ZoneType = Field(description="The zone's retail purpose.")
    polygon: list[ZonePointSchema] = Field(
        min_length=3, description="Ordered polygon vertices (at least three)."
    )
    shape: ZoneShape = Field(
        default=ZoneShape.POLYGON, description="Geometric form (polygon only)."
    )
    settings: ZoneSettingsSchema | None = Field(
        default=None, description="Optional tuning settings (sensible defaults)."
    )
    enabled: bool = Field(
        default=True, description="Whether to create the zone enabled (active)."
    )

    def polygon_to_domain(self) -> ZonePolygon:
        """Build the validated domain polygon for this request."""
        return _polygon_to_domain(self.polygon)


class UpdateZoneRequest(BaseModel):
    """
    Body for ``PATCH /zones/{id}``.

    Every field is optional; only the supplied fields are changed. Toggling
    ``enabled`` drives the enable/disable lifecycle transition.
    """

    model_config = ConfigDict(frozen=True)

    name: str | None = Field(
        default=None, min_length=1, max_length=255, description="New display name."
    )
    type: ZoneType | None = Field(default=None, description="New retail purpose.")
    polygon: list[ZonePointSchema] | None = Field(
        default=None, min_length=3, description="Replacement polygon vertices."
    )
    settings: ZoneSettingsSchema | None = Field(
        default=None, description="Replacement tuning settings."
    )
    enabled: bool | None = Field(
        default=None, description="Enable (true) or disable (false) the zone."
    )

    def polygon_to_domain(self) -> ZonePolygon | None:
        """Build the validated domain polygon, or ``None`` when unset."""
        return _polygon_to_domain(self.polygon) if self.polygon is not None else None


class CloneZoneRequest(BaseModel):
    """
    Body for ``POST /zones/{id}/clone``.

    An empty body clones with an auto-generated ``"<name> (copy)"`` name.
    """

    model_config = ConfigDict(frozen=True)

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Optional name for the clone (auto-generated when omitted).",
    )


__all__ = [
    "ZonePointSchema",
    "ZoneSettingsSchema",
    "ZoneResponse",
    "CreateZoneRequest",
    "UpdateZoneRequest",
    "CloneZoneRequest",
]
