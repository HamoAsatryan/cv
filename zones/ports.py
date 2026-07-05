"""
zones/ports.py
--------------
The persistence port for the Zones context.

The :class:`~zones.service.ZoneService` depends only on this abstraction; the
SQLAlchemy adapter in :mod:`zones.repository` implements it. Name lookups are
scoped to a camera (a zone name is unique within its camera, not globally),
mirroring the project-scoped uniqueness rules elsewhere in the platform.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from zones.domain import Zone


class ZoneRepository(ABC):
    """Persists and retrieves the :class:`~zones.domain.Zone` aggregate."""

    @abstractmethod
    def add(self, zone: Zone) -> None:
        """Persist a new zone."""
        raise NotImplementedError

    @abstractmethod
    def get(self, zone_id: UUID) -> Zone | None:
        """Return the zone with ``zone_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def get_by_name(self, camera_id: UUID, name: str) -> Zone | None:
        """Return the zone named ``name`` on ``camera_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def exists_by_name(self, camera_id: UUID, name: str) -> bool:
        """Return whether ``name`` is taken on ``camera_id``."""
        raise NotImplementedError

    @abstractmethod
    def update(self, zone: Zone) -> None:
        """Persist mutations to an existing zone."""
        raise NotImplementedError

    @abstractmethod
    def remove(self, zone_id: UUID) -> None:
        """Delete the zone with ``zone_id`` (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def list_for_camera(self, camera_id: UUID) -> list[Zone]:
        """Return every zone belonging to ``camera_id``."""
        raise NotImplementedError


__all__ = ["ZoneRepository"]
