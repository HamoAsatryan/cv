"""
runtime/supervisors/camera.py
-----------------------------
:class:`CameraSupervisor` — the live supervision of cameras across every project.

A camera is a project resource, and the frozen Cameras context scopes every read
to a project (a camera name is unique *within* its project). The supervisor
walks the tenancy hierarchy — organizations → projects → cameras — using only the
public services, so it can present a *platform-wide* view of cameras that the
per-project services cannot give on their own.

It owns no session: every operation opens a short
:class:`~identity.infrastructure.database.UnitOfWork` over the processing
container's shared database, does its work, commits, and closes — mirroring the
request-scoped pattern the REST layer uses. It performs no domain work; it only
enumerates and drives the :class:`~cameras.service.CameraService` and reports the
context's own :class:`~cameras.domain.CameraHealth` value objects.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from uuid import UUID

from cameras.domain import Camera, CameraHealth
from cameras.service import CameraService
from organizations import OrganizationService
from processing.api.container import ProcessingContainer
from projects import ProjectService

logger = logging.getLogger(__name__)

#: A camera lifecycle transition invoked on the service: ``service.op(id)``.
_CameraOp = Callable[[UUID], Camera]


class CameraSupervisor:
    """
    Enumerates and supervises cameras platform-wide via the public services.

    Args:
        processing: The processing container, whose identity container provides
            the organization/project services and unit of work, and which builds
            the session-bound :class:`~cameras.service.CameraService`.
    """

    def __init__(self, processing: ProcessingContainer) -> None:
        self._container = processing
        self._lock = threading.Lock()

    # ── Enumeration ───────────────────────────────────────────────────────
    def list_cameras(self) -> list[Camera]:
        """Return every camera across every organization and project."""
        with self._lock:
            uow = self._container.identity.unit_of_work()
            try:
                identity = self._container.identity
                cameras = _collect_cameras(
                    org_service=identity.organization_service(uow.session),
                    project_service=identity.project_service(uow.session),
                    camera_service=self._container.camera_service(uow.session),
                )
                uow.commit()
                return cameras
            except Exception:
                uow.rollback()
                raise
            finally:
                uow.session.close()

    # ── Startup restore ───────────────────────────────────────────────────
    def restore(self) -> list[Camera]:
        """
        Load the set of administratively-enabled cameras (startup restore).

        Cameras are the *sources* the processing jobs attach to; restoring them
        means making the enabled set known and available to the rest of the
        runtime. Actual stream capture is owned by the processing pipelines
        (see :class:`~runtime.supervisors.processing.ProcessingSupervisor`), so
        this step reads and reports rather than opening any device.

        Returns:
            The enabled cameras (status other than ``DISABLED``).
        """
        enabled = [camera for camera in self.list_cameras() if camera.is_enabled]
        logger.info(
            "camera supervisor restored %d enabled camera(s)", len(enabled)
        )
        return enabled

    # ── Health ────────────────────────────────────────────────────────────
    def health(self) -> list[CameraHealth]:
        """Return a health snapshot for every camera across every project."""
        with self._lock:
            uow = self._container.identity.unit_of_work()
            try:
                identity = self._container.identity
                camera_service = self._container.camera_service(uow.session)
                cameras = _collect_cameras(
                    org_service=identity.organization_service(uow.session),
                    project_service=identity.project_service(uow.session),
                    camera_service=camera_service,
                )
                snapshots = [
                    camera_service.health_check(camera.camera_id)
                    for camera in cameras
                ]
                uow.commit()
                return snapshots
            except Exception:
                uow.rollback()
                raise
            finally:
                uow.session.close()

    # ── Lifecycle control ─────────────────────────────────────────────────
    def start_camera(self, camera_id: UUID) -> Camera:
        """Start a camera's stream (persisted operational state)."""
        return self._transition(camera_id, "start")

    def stop_camera(self, camera_id: UUID) -> Camera:
        """Stop a camera's stream (persisted operational state)."""
        return self._transition(camera_id, "stop")

    def restart_camera(self, camera_id: UUID) -> Camera:
        """Restart a camera's stream (persisted operational state)."""
        return self._transition(camera_id, "restart")

    def _transition(self, camera_id: UUID, op_name: str) -> Camera:
        with self._lock:
            uow = self._container.identity.unit_of_work()
            try:
                service = self._container.camera_service(uow.session)
                operation: _CameraOp = getattr(service, op_name)
                camera = operation(camera_id)
                uow.commit()
                return camera
            except Exception:
                uow.rollback()
                raise
            finally:
                uow.session.close()


def _collect_cameras(
    *,
    org_service: OrganizationService,
    project_service: ProjectService,
    camera_service: CameraService,
) -> list[Camera]:
    """Walk organizations → projects → cameras through the public services."""
    cameras: list[Camera] = []
    for organization in org_service.list_all():
        projects = project_service.list_for_organization(
            organization.organization_id
        )
        for project in projects:
            cameras.extend(camera_service.list_for_project(project.project_id))
    return cameras


__all__ = ["CameraSupervisor"]
