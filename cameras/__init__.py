"""
cameras
-------
The Camera Management bounded context: cameras as first-class project resources.

A :class:`~cameras.domain.Camera` is a physical video source (RTSP, a video
file, a USB device, or a future adapter) that belongs to exactly one project and
produces events through the existing processing pipeline. This context owns the
camera domain model, its lifecycle use cases, its RBAC vocabulary, and its
persistence — nothing more.

It is a **completely independent** Clean Architecture module. It builds on the
Identity foundation (roles, the RBAC registry, the shared database ``Base``, the
clock) and the Projects context (a camera's owning project), but it never
imports or modifies any frozen analytics subsystem — Analytics, Storage,
Business, Recommendation, Dashboard, the Composition Root, or the analytics REST
API. Consumers reach the context only through this façade and the service
abstraction, wired by :func:`~cameras.factory.build_camera_service`.

Rings (innermost → outermost):

* ``cameras.domain``      — the aggregate, value objects, enums (no deps)
* ``cameras.permissions`` — the RBAC vocabulary + role grants
* ``cameras.ports``       — the persistence abstraction
* ``cameras.service``     — the lifecycle/configuration/health use cases
* ``cameras.repository`` / ``cameras.orm`` — the SQLAlchemy adapter
* ``cameras.factory``     — composition of a session-bound service
"""

from __future__ import annotations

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
from cameras.errors import (
    CameraAlreadyExistsError,
    CameraError,
    CameraNotFoundError,
    CameraStateError,
)
from cameras.factory import build_camera_service
from cameras.orm import CameraORM
from cameras.permissions import (
    ALL_CAMERA_PERMISSIONS,
    CAMERA_CREATE,
    CAMERA_DELETE,
    CAMERA_READ,
    CAMERA_RESTART,
    CAMERA_START,
    CAMERA_STOP,
    CAMERA_UPDATE,
    default_camera_registry,
    register_camera_permissions,
)
from cameras.ports import CameraRepository
from cameras.repository import SqlCameraRepository
from cameras.service import CameraService

__all__ = [
    # Domain
    "Camera",
    "CameraHealth",
    "CameraSettings",
    "CameraStatus",
    "CameraType",
    "HealthState",
    "ReconnectPolicy",
    "Resolution",
    # Errors
    "CameraError",
    "CameraNotFoundError",
    "CameraAlreadyExistsError",
    "CameraStateError",
    # Permissions
    "CAMERA_CREATE",
    "CAMERA_READ",
    "CAMERA_UPDATE",
    "CAMERA_DELETE",
    "CAMERA_START",
    "CAMERA_STOP",
    "CAMERA_RESTART",
    "ALL_CAMERA_PERMISSIONS",
    "register_camera_permissions",
    "default_camera_registry",
    # Ports / persistence
    "CameraRepository",
    "SqlCameraRepository",
    "CameraORM",
    # Service / composition
    "CameraService",
    "build_camera_service",
]
