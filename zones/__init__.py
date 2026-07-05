"""
zones
-----
The Zone Management bounded context: zones as first-class camera resources.

A :class:`~zones.domain.Zone` is a *logical area* (a polygon) drawn on the frame
of exactly one camera — an entry, a checkout, an aisle, a queue. This context
owns the zone domain model, its geometry, its lifecycle use cases, its RBAC
vocabulary, and its persistence — nothing more.

It is a **completely independent** Clean Architecture module. It builds on the
Identity foundation (roles, the RBAC registry, the shared database ``Base``, the
clock), the Projects context (a camera's owning project drives authorization),
and the Cameras context (a zone's owning camera), and it is composed at the
composition root. It never imports or modifies Analytics, Storage, Business,
Recommendation, or Dashboard, and it does **not** integrate with Processing yet.
The geometry surface (:meth:`~zones.domain.Zone.contains`,
:meth:`~zones.domain.Zone.intersects`, :meth:`~zones.domain.Zone.center`,
:meth:`~zones.domain.Zone.area`) is modelled so those subsystems can attach
later without a redesign.

Rings (innermost → outermost):

* ``zones.domain``      — the aggregate, geometry value objects, enums (no deps)
* ``zones.permissions`` — the RBAC vocabulary + role grants
* ``zones.ports``       — the persistence abstraction
* ``zones.service``     — the lifecycle/configuration/clone use cases
* ``zones.repository`` / ``zones.orm`` — the SQLAlchemy adapter
* ``zones.factory``     — composition of a session-bound service
"""

from __future__ import annotations

from zones.domain import (
    Zone,
    ZonePoint,
    ZonePolygon,
    ZoneSettings,
    ZoneShape,
    ZoneStatus,
    ZoneType,
)
from zones.errors import (
    ZoneAlreadyExistsError,
    ZoneError,
    ZoneNotFoundError,
)
from zones.factory import build_zone_service
from zones.orm import ZoneORM
from zones.permissions import (
    ALL_ZONE_PERMISSIONS,
    ZONE_CREATE,
    ZONE_DELETE,
    ZONE_READ,
    ZONE_UPDATE,
    default_zone_registry,
    register_zone_permissions,
)
from zones.ports import ZoneRepository
from zones.repository import SqlZoneRepository
from zones.service import ZoneService

__all__ = [
    # Domain
    "Zone",
    "ZonePoint",
    "ZonePolygon",
    "ZoneSettings",
    "ZoneShape",
    "ZoneStatus",
    "ZoneType",
    # Errors
    "ZoneError",
    "ZoneNotFoundError",
    "ZoneAlreadyExistsError",
    # Permissions
    "ZONE_CREATE",
    "ZONE_READ",
    "ZONE_UPDATE",
    "ZONE_DELETE",
    "ALL_ZONE_PERMISSIONS",
    "register_zone_permissions",
    "default_zone_registry",
    # Ports / persistence
    "ZoneRepository",
    "SqlZoneRepository",
    "ZoneORM",
    # Service / composition
    "ZoneService",
    "build_zone_service",
]
