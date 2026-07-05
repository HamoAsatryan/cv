"""
runtime/supervisors/processing.py
---------------------------------
:class:`ProcessingSupervisor` — the live supervision of processing-job runs.

A processing job is the *desired, persisted* processing of one camera; its live
execution is owned by the frozen :class:`~processing.ports.ProcessingEngine`. The
supervisor is the runtime's bridge between the two: it

* **restores** on startup — reconnects the pipelines of every job whose persisted
  state was ``RUNNING`` before the last shutdown;
* **controls** job lifecycle (start / stop / restart / pause / resume) through the
  public :class:`~processing.service.ProcessingService`, so persisted state and
  the live engine stay in step;
* **recovers** crashes — when a job that *should* be running is no longer live
  (or has faulted), it restarts the job according to its camera's
  :class:`~cameras.domain.ReconnectPolicy` (bounded retries, spaced by the
  policy's backoff).

It tracks a small in-memory *desired-running* set (the jobs the runtime intends
to keep alive) plus per-job recovery bookkeeping. It performs no domain work and
opens only short units of work over the shared database.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from cameras.errors import CameraNotFoundError
from organizations import OrganizationService
from processing.api.container import ProcessingContainer
from processing.domain import ProcessingHealth, ProcessingJob, ProcessingState
from processing.errors import ProcessingJobNotFoundError
from processing.service import ProcessingService, ProcessingStatus
from projects import ProjectService

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _Recovery:
    """Per-job recovery bookkeeping for the desired-running set."""

    attempts: int = 0
    last_attempt_monotonic: float | None = None


class ProcessingSupervisor:
    """
    Supervises processing-job runs: restore, lifecycle control, and recovery.

    Args:
        processing: The processing container, providing the shared engine, the
            session-bound :class:`~processing.service.ProcessingService` and
            :class:`~cameras.service.CameraService`, and the tenancy services
            used to enumerate jobs platform-wide.
    """

    def __init__(self, processing: ProcessingContainer) -> None:
        self._container = processing
        self._engine = processing.engine
        self._lock = threading.Lock()
        #: Jobs the runtime intends to keep alive → their recovery bookkeeping.
        self._desired: dict[UUID, _Recovery] = {}

    # ── Enumeration ───────────────────────────────────────────────────────
    def list_jobs(self) -> list[ProcessingJob]:
        """Return every processing job across every organization and project."""
        uow = self._container.identity.unit_of_work()
        try:
            identity = self._container.identity
            jobs = _collect_jobs(
                org_service=identity.organization_service(uow.session),
                project_service=identity.project_service(uow.session),
                processing_service=self._container.processing_service(uow.session),
            )
            uow.commit()
            return jobs
        except Exception:
            uow.rollback()
            raise
        finally:
            uow.session.close()

    # ── Startup restore ───────────────────────────────────────────────────
    def restore(self) -> list[UUID]:
        """
        Reconnect the pipelines of jobs that were running before shutdown.

        Every job whose *persisted* state is ``RUNNING`` is restarted on the
        engine (a fresh live run) and added to the desired-running set so the
        recovery loop keeps it alive thereafter.

        Returns:
            The ids of the jobs whose pipelines were reconnected.
        """
        restored: list[UUID] = []
        uow = self._container.identity.unit_of_work()
        try:
            identity = self._container.identity
            processing_service = self._container.processing_service(uow.session)
            all_jobs = _collect_jobs(
                org_service=identity.organization_service(uow.session),
                project_service=identity.project_service(uow.session),
                processing_service=processing_service,
            )
            running = [
                job for job in all_jobs if job.state is ProcessingState.RUNNING
            ]
            for job in running:
                processing_service.restart(job.job_id)
                restored.append(job.job_id)
            uow.commit()
        except Exception:
            uow.rollback()
            raise
        finally:
            uow.session.close()

        with self._lock:
            for job_id in restored:
                self._desired[job_id] = _Recovery()
        logger.info(
            "processing supervisor restored %d running job(s)", len(restored)
        )
        return restored

    # ── Lifecycle control ─────────────────────────────────────────────────
    def start_job(self, job_id: UUID) -> ProcessingStatus:
        """Start a job and track it as desired-running."""
        status = self._drive(job_id, "start")
        self._mark_desired(job_id)
        return status

    def restart_job(self, job_id: UUID) -> ProcessingStatus:
        """Restart a job and track it as desired-running."""
        status = self._drive(job_id, "restart")
        self._mark_desired(job_id)
        return status

    def stop_job(self, job_id: UUID) -> ProcessingStatus:
        """Stop a job and drop it from the desired-running set."""
        status = self._drive(job_id, "stop")
        self._unmark_desired(job_id)
        return status

    def pause_job(self, job_id: UUID) -> ProcessingStatus:
        """Pause a running job (it remains desired-running)."""
        return self._drive(job_id, "pause")

    def resume_job(self, job_id: UUID) -> ProcessingStatus:
        """Resume a paused job."""
        status = self._drive(job_id, "resume")
        self._mark_desired(job_id)
        return status

    def _drive(self, job_id: UUID, op_name: str) -> ProcessingStatus:
        uow = self._container.identity.unit_of_work()
        try:
            service = self._container.processing_service(uow.session)
            operation: Callable[[UUID], ProcessingStatus] = getattr(
                service, op_name
            )
            status = operation(job_id)
            uow.commit()
            return status
        except Exception:
            uow.rollback()
            raise
        finally:
            uow.session.close()

    def stop_all(self) -> None:
        """
        Stop every live run (the pipelines) without touching persisted state.

        Called during shutdown *before* the event bus is flushed, so no new
        events are published while the storage bridge drains. The persisted job
        records are deliberately left as-is (``RUNNING``), which is what lets a
        subsequent :meth:`restore` reconnect them on the next startup.
        """
        self._engine.close()
        logger.info("processing supervisor stopped all live runs")

    # ── Health ────────────────────────────────────────────────────────────
    def health(self) -> list[ProcessingHealth]:
        """Return a health snapshot for every processing job."""
        uow = self._container.identity.unit_of_work()
        try:
            identity = self._container.identity
            service = self._container.processing_service(uow.session)
            jobs = _collect_jobs(
                org_service=identity.organization_service(uow.session),
                project_service=identity.project_service(uow.session),
                processing_service=service,
            )
            snapshots = [service.health(job.job_id) for job in jobs]
            uow.commit()
            return snapshots
        except Exception:
            uow.rollback()
            raise
        finally:
            uow.session.close()

    def running_job_ids(self) -> list[UUID]:
        """Return the ids of jobs with a live run in the ``RUNNING`` state."""
        running: list[UUID] = []
        for job in self.list_jobs():
            session = self._engine.status(job.job_id)
            if session is not None and session.state is ProcessingState.RUNNING:
                running.append(job.job_id)
        return running

    @property
    def desired_running(self) -> frozenset[UUID]:
        """The set of jobs the runtime currently intends to keep alive."""
        with self._lock:
            return frozenset(self._desired)

    # ── Recovery ──────────────────────────────────────────────────────────
    def recover_once(self) -> list[UUID]:
        """
        Reconcile the desired-running set once, restarting crashed jobs.

        For each job the runtime intends to keep alive, the live engine session
        is inspected:

        * ``RUNNING`` / ``PAUSED`` — healthy; the retry counter is reset.
        * ``COMPLETED`` — a finite source finished normally; the job is dropped
          from the desired set (not a crash).
        * not live, or ``ERROR`` / ``STOPPED`` — treated as a crash and restarted
          according to the camera's :class:`~cameras.domain.ReconnectPolicy`
          (bounded retries, spaced by ``backoff_seconds``).

        Returns:
            The ids of the jobs actually restarted on this pass.
        """
        with self._lock:
            candidates = list(self._desired)
        recovered: list[UUID] = []
        for job_id in candidates:
            if self._reconcile(job_id):
                recovered.append(job_id)
        return recovered

    def _reconcile(self, job_id: UUID) -> bool:
        """Reconcile a single desired job; return whether it was restarted."""
        session = self._engine.status(job_id)
        if session is not None and session.state in (
            ProcessingState.RUNNING,
            ProcessingState.PAUSED,
        ):
            with self._lock:
                record = self._desired.get(job_id)
                if record is not None:
                    record.attempts = 0
            return False
        if session is not None and session.state is ProcessingState.COMPLETED:
            self._unmark_desired(job_id)
            logger.info("processing job %s completed; no recovery needed", job_id)
            return False
        return self._attempt_recovery(job_id)

    def _attempt_recovery(self, job_id: UUID) -> bool:
        """Restart a crashed job per its camera's reconnect policy."""
        with self._lock:
            record = self._desired.get(job_id)
            if record is None:
                return False
            attempts = record.attempts
            last = record.last_attempt_monotonic

        uow = self._container.identity.unit_of_work()
        try:
            processing_service = self._container.processing_service(uow.session)
            camera_service = self._container.camera_service(uow.session)
            try:
                job = processing_service.get(job_id)
                camera = camera_service.get(job.camera_id)
            except (ProcessingJobNotFoundError, CameraNotFoundError):
                uow.commit()
                self._unmark_desired(job_id)
                logger.warning(
                    "abandoning recovery of job %s: job or camera is gone", job_id
                )
                return False

            policy = camera.settings.reconnect
            if not policy.enabled:
                uow.commit()
                self._unmark_desired(job_id)
                logger.warning(
                    "job %s crashed but its camera disables reconnect; "
                    "abandoning",
                    job_id,
                )
                return False

            if policy.max_retries != 0 and attempts >= policy.max_retries:
                uow.commit()
                self._unmark_desired(job_id)
                logger.error(
                    "giving up on job %s after %d reconnect attempt(s)",
                    job_id,
                    attempts,
                )
                return False

            now = time.monotonic()
            if last is not None and (now - last) < policy.backoff_seconds:
                uow.commit()
                return False  # still within the backoff window

            processing_service.restart(job_id)
            uow.commit()
        except Exception:
            uow.rollback()
            logger.exception("error while recovering processing job %s", job_id)
            return False
        finally:
            uow.session.close()

        with self._lock:
            record = self._desired.get(job_id)
            if record is not None:
                record.attempts = attempts + 1
                record.last_attempt_monotonic = time.monotonic()
        logger.info(
            "recovered processing job %s (reconnect attempt %d)",
            job_id,
            attempts + 1,
        )
        return True

    # ── Internals ─────────────────────────────────────────────────────────
    def _mark_desired(self, job_id: UUID) -> None:
        with self._lock:
            self._desired[job_id] = _Recovery()

    def _unmark_desired(self, job_id: UUID) -> None:
        with self._lock:
            self._desired.pop(job_id, None)


def _collect_jobs(
    *,
    org_service: OrganizationService,
    project_service: ProjectService,
    processing_service: ProcessingService,
) -> list[ProcessingJob]:
    """Walk organizations → projects → jobs through the public services."""
    jobs: list[ProcessingJob] = []
    for organization in org_service.list_all():
        projects = project_service.list_for_organization(
            organization.organization_id
        )
        for project in projects:
            jobs.extend(processing_service.list_for_project(project.project_id))
    return jobs


__all__ = ["ProcessingSupervisor"]
