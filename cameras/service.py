"""
cameras/service.py
------------------
The :class:`CameraService` — the camera lifecycle and configuration use cases.

The service owns no session (the caller's unit of work does) and performs no
I/O beyond the injected :class:`~cameras.ports.CameraRepository` and
:class:`~identity.ports.clock.Clock`. It enforces the context's invariants —
a camera name is unique within its project, and lifecycle transitions follow the
:class:`~cameras.domain.Camera` state machine — and translates violations into
the context's domain-typed errors.

It deliberately does **not** open real video streams: ``start``/``stop``/
``restart`` mutate the persisted operational *state* of the camera record. The
future Processing Pipeline will observe that state and manage the actual
capture, which is why the aggregate already carries everything (URL, type,
settings, :attr:`~cameras.domain.Camera.event_source`) that pipeline needs.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from identity.ports.clock import Clock

from cameras.domain import (
    Camera,
    CameraHealth,
    CameraSettings,
    CameraStatus,
    CameraType,
    HealthState,
)
from cameras.errors import CameraAlreadyExistsError, CameraNotFoundError
from cameras.ports import CameraRepository

#: A pure state transition: ``(camera, now) -> new camera``.
_Transition = Callable[[Camera, datetime], Camera]


class CameraService:
    """Camera lifecycle, configuration, and health use cases."""

    def __init__(self, *, cameras: CameraRepository, clock: Clock) -> None:
        self._cameras = cameras
        self._clock = clock

    # ── Creation / retrieval ──────────────────────────────────────────────
    def create(
        self,
        *,
        project_id: UUID,
        name: str,
        stream_url: str,
        type: CameraType,
        settings: CameraSettings | None = None,
        enabled: bool = True,
    ) -> Camera:
        """
        Create a camera in a project.

        The camera starts ``STOPPED`` when ``enabled`` (ready to be started) or
        ``DISABLED`` otherwise.

        Raises:
            CameraAlreadyExistsError: The name is taken within the project.
            ValueError: The stream URL is invalid for the camera type.
        """
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("camera name must not be empty")
        if self._cameras.exists_by_name(project_id, cleaned):
            raise CameraAlreadyExistsError(
                f"camera name {cleaned!r} is already taken in this project"
            )
        now = self._clock.now()
        camera = Camera(
            camera_id=uuid4(),
            project_id=project_id,
            name=cleaned,
            stream_url=stream_url,
            type=type,
            status=CameraStatus.STOPPED if enabled else CameraStatus.DISABLED,
            settings=settings if settings is not None else CameraSettings(),
            created_at=now,
            updated_at=now,
        )
        self._cameras.add(camera)
        return camera

    def get(self, camera_id: UUID) -> Camera:
        """
        Return the camera with ``camera_id``.

        Raises:
            CameraNotFoundError: No such camera.
        """
        camera = self._cameras.get(camera_id)
        if camera is None:
            raise CameraNotFoundError(f"no camera with id {camera_id}")
        return camera

    def list_for_project(self, project_id: UUID) -> list[Camera]:
        """Return every camera belonging to a project."""
        return self._cameras.list_for_project(project_id)

    # ── Configuration ─────────────────────────────────────────────────────
    def update(
        self,
        camera_id: UUID,
        *,
        name: str | None = None,
        stream_url: str | None = None,
        type: CameraType | None = None,
        settings: CameraSettings | None = None,
        enabled: bool | None = None,
    ) -> Camera:
        """
        Apply a partial update to a camera and persist it.

        Only the supplied fields change. Renaming to a name already used by
        another camera in the same project is rejected. Toggling ``enabled``
        drives the enable/disable lifecycle transition.

        Raises:
            CameraNotFoundError: No such camera.
            CameraAlreadyExistsError: The new name collides within the project.
            ValueError: A new stream URL is invalid for the (new) type.
        """
        camera = self.get(camera_id)
        now = self._clock.now()

        if name is not None:
            cleaned = name.strip()
            if not cleaned:
                raise ValueError("camera name must not be empty")
            if cleaned != camera.name and self._cameras.exists_by_name(
                camera.project_id, cleaned
            ):
                raise CameraAlreadyExistsError(
                    f"camera name {cleaned!r} is already taken in this project"
                )
            camera = camera.rename(cleaned, now=now)

        if stream_url is not None or type is not None:
            camera = camera.with_stream(
                stream_url=stream_url if stream_url is not None else camera.stream_url,
                type=type,
                now=now,
            )

        if settings is not None:
            camera = camera.with_settings(settings, now=now)

        if enabled is not None:
            camera = (
                camera.enable(now=now) if enabled else camera.disable(now=now)
            )

        self._cameras.update(camera)
        return camera

    def delete(self, camera_id: UUID) -> None:
        """
        Delete a camera.

        Raises:
            CameraNotFoundError: No such camera.
        """
        self.get(camera_id)  # existence check (404 semantics)
        self._cameras.remove(camera_id)

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def enable(self, camera_id: UUID) -> Camera:
        """Enable a camera (``DISABLED`` → ``STOPPED``)."""
        return self._transition(camera_id, lambda c, now: c.enable(now=now))

    def disable(self, camera_id: UUID) -> Camera:
        """Disable a camera, stopping it if it was running."""
        return self._transition(camera_id, lambda c, now: c.disable(now=now))

    def start(self, camera_id: UUID) -> Camera:
        """
        Start a camera's stream.

        Raises:
            CameraStateError: The camera is disabled.
        """
        return self._transition(camera_id, lambda c, now: c.start(now=now))

    def stop(self, camera_id: UUID) -> Camera:
        """
        Stop a camera's stream.

        Raises:
            CameraStateError: The camera is disabled.
        """
        return self._transition(camera_id, lambda c, now: c.stop(now=now))

    def restart(self, camera_id: UUID) -> Camera:
        """
        Restart a camera's stream.

        Raises:
            CameraStateError: The camera is disabled.
        """
        return self._transition(camera_id, lambda c, now: c.restart(now=now))

    # ── Health ────────────────────────────────────────────────────────────
    def health_check(self, camera_id: UUID) -> CameraHealth:
        """
        Return a :class:`~cameras.domain.CameraHealth` snapshot for a camera.

        The classification is derived from the persisted operational state; a
        future pipeline can enrich this with live probe results without changing
        the interface.

        Raises:
            CameraNotFoundError: No such camera.
        """
        camera = self.get(camera_id)
        state, detail = _classify_health(camera.status, camera.last_error)
        return CameraHealth(
            camera_id=camera.camera_id,
            status=camera.status,
            state=state,
            detail=detail,
            checked_at=self._clock.now(),
            last_started_at=camera.last_started_at,
            last_error=camera.last_error,
        )

    # ── Internals ─────────────────────────────────────────────────────────
    def _transition(self, camera_id: UUID, apply: _Transition) -> Camera:
        camera = self.get(camera_id)
        updated = apply(camera, self._clock.now())
        self._cameras.update(updated)
        return updated


def _classify_health(
    status: CameraStatus, last_error: str | None
) -> tuple[HealthState, str]:
    """Map an operational status onto a health classification and message."""
    if status is CameraStatus.RUNNING:
        return HealthState.HEALTHY, "camera is running"
    if status is CameraStatus.ERROR:
        return HealthState.UNHEALTHY, last_error or "camera is in an error state"
    if status is CameraStatus.STOPPED:
        return HealthState.DEGRADED, "camera is enabled but stopped"
    return HealthState.UNKNOWN, "camera is disabled"


__all__ = ["CameraService"]
