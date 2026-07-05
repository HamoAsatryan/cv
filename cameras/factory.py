"""
cameras/factory.py
------------------
Composition helper for the Cameras context: build a
:class:`~cameras.service.CameraService` bound to a session.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from identity.ports.clock import Clock

from cameras.repository import SqlCameraRepository
from cameras.service import CameraService


def build_camera_service(session: Session, *, clock: Clock) -> CameraService:
    """Build a :class:`CameraService` bound to ``session``."""
    return CameraService(cameras=SqlCameraRepository(session), clock=clock)


__all__ = ["build_camera_service"]
