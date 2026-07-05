"""
processing/service.py
---------------------
The :class:`ProcessingService` — the processing-job lifecycle use cases.

The service is the transactional boundary between the persisted
:class:`~processing.domain.ProcessingJob` record and the live runtime owned by
the :class:`~processing.ports.ProcessingEngine`. Each control action mutates the
job's persisted state through the domain state machine *and* drives the engine,
so the record always reflects the last requested operation while the engine
reflects the live execution. A :meth:`status` call fuses the two: the persisted
record plus the engine's live :class:`~processing.domain.ProcessingSession`.

It owns no session (the caller's unit of work does) and performs no I/O beyond
the injected :class:`~processing.ports.ProcessingJobRepository`,
:class:`~cameras.ports.CameraRepository`, :class:`~identity.ports.clock.Clock`,
and the engine. Every failure is a Processing- or Camera-typed domain error, so
the presentation layer maps status codes without seeing infrastructure types.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID, uuid4

from cameras.domain import Camera
from cameras.errors import CameraNotFoundError
from cameras.ports import CameraRepository
from identity.ports.clock import Clock

from processing.domain import (
    ProcessingHealth,
    ProcessingJob,
    ProcessingProfile,
    ProcessingSession,
    ProcessingState,
    classify_health,
)
from processing.errors import (
    ProcessingJobAlreadyExistsError,
    ProcessingJobNotFoundError,
)
from processing.ports import ProcessingEngine, ProcessingJobRepository

__all__ = ["ProcessingService", "ProcessingStatus"]


@dataclass(frozen=True, slots=True)
class ProcessingStatus:
    """
    The fused read-model of a job: its persisted record plus live runtime.

    Attributes:
        job: The persisted :class:`ProcessingJob` (last requested state).
        session: The engine's live session snapshot, or ``None`` if not live.
        health: The derived health snapshot (live when running, else from the
            persisted record).
    """

    job: ProcessingJob
    session: ProcessingSession | None
    health: ProcessingHealth

    @property
    def effective_state(self) -> ProcessingState:
        """The live state when a run exists, else the persisted state."""
        return self.session.state if self.session is not None else self.job.state


class ProcessingService:
    """Processing-job lifecycle, configuration, status, and health use cases."""

    def __init__(
        self,
        *,
        jobs: ProcessingJobRepository,
        cameras: CameraRepository,
        engine: ProcessingEngine,
        clock: Clock,
    ) -> None:
        self._jobs = jobs
        self._cameras = cameras
        self._engine = engine
        self._clock = clock

    # ── Creation / retrieval ──────────────────────────────────────────────
    def create(
        self,
        *,
        camera_id: UUID,
        name: str,
        profile: ProcessingProfile,
    ) -> ProcessingJob:
        """
        Create a processing job attached to a camera.

        The job inherits its camera's project for authorization scoping and
        starts in the ``PENDING`` state (never auto-started).

        Raises:
            CameraNotFoundError: No camera with ``camera_id``.
            ProcessingJobAlreadyExistsError: The name is taken in the project.
            ValueError: The name is empty.
        """
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("processing job name must not be empty")
        camera = self._require_camera(camera_id)
        if self._jobs.exists_by_name(camera.project_id, cleaned):
            raise ProcessingJobAlreadyExistsError(
                f"processing job name {cleaned!r} is already taken in this project"
            )
        now = self._clock.now()
        job = ProcessingJob(
            job_id=uuid4(),
            camera_id=camera.camera_id,
            project_id=camera.project_id,
            name=cleaned,
            profile=profile,
            state=ProcessingState.PENDING,
            created_at=now,
            updated_at=now,
        )
        self._jobs.add(job)
        return job

    def get(self, job_id: UUID) -> ProcessingJob:
        """
        Return the job with ``job_id``.

        Raises:
            ProcessingJobNotFoundError: No such job.
        """
        job = self._jobs.get(job_id)
        if job is None:
            raise ProcessingJobNotFoundError(f"no processing job with id {job_id}")
        return job

    def list_for_project(self, project_id: UUID) -> list[ProcessingJob]:
        """Return every job belonging to a project."""
        return self._jobs.list_for_project(project_id)

    def list_for_camera(self, camera_id: UUID) -> list[ProcessingJob]:
        """Return every job attached to a camera."""
        return self._jobs.list_for_camera(camera_id)

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def start(self, job_id: UUID) -> ProcessingStatus:
        """
        Start a job's processing run.

        Raises:
            ProcessingJobNotFoundError: No such job.
            CameraNotFoundError: The attached camera no longer exists.
            ProcessingStateError: The job is already active.
        """
        job = self.get(job_id)
        camera = self._require_camera(job.camera_id)
        started = job.start(now=self._clock.now())
        self._jobs.update(started)
        self._engine.start(started, camera)
        return self.status(job_id)

    def stop(self, job_id: UUID) -> ProcessingStatus:
        """
        Stop a job's processing run.

        Raises:
            ProcessingJobNotFoundError: No such job.
            ProcessingStateError: The job was never started.
        """
        job = self.get(job_id)
        stopped = job.stop(now=self._clock.now())
        self._jobs.update(stopped)
        self._engine.stop(job_id)
        return self.status(job_id)

    def restart(self, job_id: UUID) -> ProcessingStatus:
        """
        Restart a job's processing run (stop → start).

        Raises:
            ProcessingJobNotFoundError: No such job.
            CameraNotFoundError: The attached camera no longer exists.
        """
        job = self.get(job_id)
        camera = self._require_camera(job.camera_id)
        restarted = job.restart(now=self._clock.now())
        self._jobs.update(restarted)
        self._engine.restart(restarted, camera)
        return self.status(job_id)

    def pause(self, job_id: UUID) -> ProcessingStatus:
        """
        Pause a running job.

        Raises:
            ProcessingJobNotFoundError: No such job.
            ProcessingStateError: The job is not running.
        """
        job = self.get(job_id)
        paused = job.pause(now=self._clock.now())
        self._jobs.update(paused)
        self._engine.pause(job_id)
        return self.status(job_id)

    def resume(self, job_id: UUID) -> ProcessingStatus:
        """
        Resume a paused job.

        Raises:
            ProcessingJobNotFoundError: No such job.
            ProcessingStateError: The job is not paused.
        """
        job = self.get(job_id)
        resumed = job.resume(now=self._clock.now())
        self._jobs.update(resumed)
        self._engine.resume(job_id)
        return self.status(job_id)

    def delete(self, job_id: UUID) -> None:
        """
        Stop (if live) and delete a job.

        Raises:
            ProcessingJobNotFoundError: No such job.
        """
        self.get(job_id)  # existence check (404 semantics)
        self._engine.stop(job_id)
        self._jobs.remove(job_id)

    # ── Status / health ───────────────────────────────────────────────────
    def status(self, job_id: UUID) -> ProcessingStatus:
        """
        Return the fused status (persisted record + live session + health).

        Raises:
            ProcessingJobNotFoundError: No such job.
        """
        job = self.get(job_id)
        session = self._engine.status(job_id)
        health = self.health(job_id)
        return ProcessingStatus(job=job, session=session, health=health)

    def health(self, job_id: UUID) -> ProcessingHealth:
        """
        Return a :class:`~processing.domain.ProcessingHealth` snapshot.

        Prefers the engine's live health when a run exists; otherwise derives it
        from the persisted record.

        Raises:
            ProcessingJobNotFoundError: No such job.
        """
        job = self.get(job_id)
        live = self._engine.health(job_id)
        if live is not None:
            return live
        state, detail = classify_health(job.state, job.last_error)
        return ProcessingHealth(
            job_id=job.job_id,
            state=job.state,
            health=state,
            detail=detail,
            checked_at=self._clock.now(),
            last_error=job.last_error,
        )

    # ── Internals ─────────────────────────────────────────────────────────
    def _require_camera(self, camera_id: UUID) -> Camera:
        camera = self._cameras.get(camera_id)
        if camera is None:
            raise CameraNotFoundError(f"no camera with id {camera_id}")
        return camera


