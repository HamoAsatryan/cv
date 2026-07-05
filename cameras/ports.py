"""
cameras/ports.py
----------------
The persistence port for the Cameras context.

The :class:`~cameras.service.CameraService` depends only on this abstraction;
the SQLAlchemy adapter in :mod:`cameras.repository` implements it. Name lookups
are scoped to a project (a camera name is unique within its project, not
globally), mirroring the project-scoped slug rule in the Projects context.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from cameras.domain import Camera


class CameraRepository(ABC):
    """Persists and retrieves the :class:`~cameras.domain.Camera` aggregate."""

    @abstractmethod
    def add(self, camera: Camera) -> None:
        """Persist a new camera."""
        raise NotImplementedError

    @abstractmethod
    def get(self, camera_id: UUID) -> Camera | None:
        """Return the camera with ``camera_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def get_by_name(self, project_id: UUID, name: str) -> Camera | None:
        """Return the camera named ``name`` in ``project_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def exists_by_name(self, project_id: UUID, name: str) -> bool:
        """Return whether ``name`` is taken within ``project_id``."""
        raise NotImplementedError

    @abstractmethod
    def update(self, camera: Camera) -> None:
        """Persist mutations to an existing camera."""
        raise NotImplementedError

    @abstractmethod
    def remove(self, camera_id: UUID) -> None:
        """Delete the camera with ``camera_id`` (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def list_for_project(self, project_id: UUID) -> list[Camera]:
        """Return every camera belonging to ``project_id``."""
        raise NotImplementedError


__all__ = ["CameraRepository"]
