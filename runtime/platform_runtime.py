"""
runtime/platform_runtime.py
---------------------------
:class:`PlatformRuntime` — the Runtime layer's top-level lifecycle facade.

This is the apex of the whole platform: the single object that brings every
frozen subsystem up as one live, end-to-end system and takes it down again
cleanly. It composes nothing itself — it delegates wiring to
:class:`~runtime.manager.RuntimeManager` (which calls only public factories) and
delegates the live lifecycle of the moving parts to the three supervisors
(:class:`~runtime.supervisors.camera.CameraSupervisor`,
:class:`~runtime.supervisors.processing.ProcessingSupervisor`,
:class:`~runtime.supervisors.health.HealthSupervisor`).

Runtime flow it realises (all on one shared event bus)::

    Organization → Project → Camera → Processing Job → Frame Source → Pipeline
        → EventBus → Storage → Analytics → Dashboard → Business → Recommendations

Startup restores enabled cameras and reconnects the pipelines of jobs that were
running, verifies health, then starts continuous health supervision (which also
paces automatic crash recovery). Shutdown stops the pipelines, flushes the bus
and storage bridge, and closes the repositories — in that order — so nothing is
lost. Unlike the single-use subsystems it owns, the runtime supports
:meth:`restart`, which tears everything down and composes a *fresh* manager.
"""

from __future__ import annotations

import logging
import threading
from types import TracebackType
from typing import TYPE_CHECKING, Optional, TypeVar

from composition import RetailIntelligencePlatform
from event_bus import EventBus
from platform_events import PlatformStarted, PlatformStopped
from processing.api.container import ProcessingContainer

from runtime.config import RuntimeConfig
from runtime.errors import RuntimeLifecycleError
from runtime.manager import RuntimeManager
from runtime.models import HealthReport, RuntimeStatus
from runtime.supervisors import (
    CameraSupervisor,
    HealthSupervisor,
    ProcessingSupervisor,
)
from runtime.supervisors.health import OnCheckCallback

if TYPE_CHECKING:
    # Typing-only: the engine is built and owned by the manager (imported there
    # lazily), and this module only drives its lifecycle. Importing it at load
    # time would be circular (the engine's translation imports ``runtime``).
    from notifications.dispatcher import DispatchRunner
    from notifications.engine import NotificationEngine

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


class PlatformRuntime:
    """
    Owns the live end-to-end platform: startup, shutdown, supervision, recovery.

    Construction is cheap and side-effect-free; all wiring happens in
    :meth:`start`. The runtime is a context manager, so the common shape is::

        with PlatformRuntime(config).start() as runtime:
            runtime.processing_supervisor.start_job(job_id)
            report = runtime.health()

    Args:
        config: The declarative composition (defaults to an all-defaults
            :class:`~runtime.config.RuntimeConfig`).
        event_bus: An event bus to wire onto. Defaults to a fresh in-process bus
            the runtime owns and recreates on each :meth:`start`. Supplying one
            pins the bus across restarts (intended for tests and embedding).
            Ignored when ``processing_container`` is supplied.
        processing_container: An already-built processing container to adopt. It
            survives :meth:`stop` / :meth:`restart` (the caller owns it), which
            is how the REST control plane keeps the identity/auth database alive
            while the live platform is toggled. ``None`` (the default) makes the
            runtime build and own its own container per :meth:`start`.
        notification_runner: The dispatch runner for the notification engine.
            ``None`` (the default) uses a background worker; tests inject an
            :class:`~notifications.dispatcher.InlineDispatchRunner` for
            deterministic delivery. Ignored when ``config.notifications`` is
            ``None``.
    """

    def __init__(
        self,
        config: Optional[RuntimeConfig] = None,
        *,
        event_bus: Optional[EventBus] = None,
        processing_container: Optional[ProcessingContainer] = None,
        notification_runner: Optional[DispatchRunner] = None,
    ) -> None:
        self._config = config if config is not None else RuntimeConfig()
        self._external_bus = event_bus
        self._external_processing = processing_container
        self._notification_runner = notification_runner

        self._manager: Optional[RuntimeManager] = None
        self._cameras: Optional[CameraSupervisor] = None
        self._processing: Optional[ProcessingSupervisor] = None
        self._health: Optional[HealthSupervisor] = None
        self._notifications: Optional[NotificationEngine] = None

        self._lock = threading.RLock()
        self._started = False
        self._closed = False

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def start(self) -> "PlatformRuntime":
        """
        Compose the platform, restore state, verify health, and supervise.

        Startup, in order:

        1. wire and start every subsystem on one shared bus (via the manager);
        2. attach the EventBus-backed storage/analytics stack (done by the
           manager's ``build_platform`` call);
        3. restore the enabled cameras (when configured);
        4. reconnect the pipelines of previously-running jobs (when configured);
        5. verify health once;
        6. start continuous health supervision (which paces recovery).

        Idempotent while already running. On any failure the partially-built
        runtime is torn down before the error propagates.

        Returns ``self`` so it can be used inline.

        Raises:
            RuntimeLifecycleError: The runtime has been permanently closed.
            RuntimeStartupError: A subsystem failed to compose or start.
        """
        with self._lock:
            if self._closed:
                raise RuntimeLifecycleError(
                    "platform runtime is closed and cannot be restarted"
                )
            if self._started:
                return self

            manager = RuntimeManager(
                self._config,
                event_bus=self._external_bus,
                processing_container=self._external_processing,
                notification_runner=self._notification_runner,
            )
            try:
                manager.start()

                # Bring the notification engine up *before* the platform goes
                # live, so it is subscribed to the bus in time to react to the
                # startup health check and the ``PlatformStarted`` event below.
                notifications = manager.notification_engine
                if notifications is not None:
                    notifications.start()

                cameras = CameraSupervisor(manager.processing)
                processing = ProcessingSupervisor(manager.processing)

                def _recover(_report: HealthReport) -> None:
                    processing.recover_once()

                on_check: list[OnCheckCallback] = (
                    [_recover] if self._config.auto_recover else []
                )
                health = HealthSupervisor(
                    platform=manager.platform,
                    camera_supervisor=cameras,
                    processing_supervisor=processing,
                    clock=manager.processing.identity.clock,
                    interval_seconds=self._config.health_interval_seconds,
                    on_check=on_check,
                    bus=manager.event_bus,
                )

                if self._config.restore_cameras:
                    cameras.restore()
                if self._config.restore_jobs:
                    processing.restore()

                health.check()  # verify health once before going live
                health.start()  # begin continuous supervision + recovery

                # The platform is fully live: announce it on the bus so the
                # notification engine (and any other subscriber) reacts.
                manager.event_bus.publish(PlatformStarted(source="runtime"))
            except BaseException:
                manager.close()
                raise

            self._manager = manager
            self._cameras = cameras
            self._processing = processing
            self._health = health
            self._notifications = notifications
            self._started = True
            logger.info("platform runtime started")
            return self

    def stop(self) -> None:
        """
        Gracefully stop the running platform (leaving it restartable).

        Shutdown, in order: stop health supervision → stop the pipelines →
        flush the EventBus and storage bridge and close the event repository →
        close the identity/tenancy repositories. Idempotent when not running.
        """
        with self._lock:
            if not self._started:
                return
            self._teardown()
            self._started = False
            logger.info("platform runtime stopped")

    def restart(self) -> "PlatformRuntime":
        """Stop the platform and start it again with a freshly-wired manager."""
        with self._lock:
            if self._closed:
                raise RuntimeLifecycleError(
                    "platform runtime is closed and cannot be restarted"
                )
            self.stop()
            return self.start()

    def close(self) -> None:
        """Permanently shut the runtime down; it cannot be restarted after."""
        with self._lock:
            if self._closed:
                return
            if self._started:
                self._teardown()
            self._started = False
            self._closed = True
            logger.info("platform runtime closed")

    def _teardown(self) -> None:
        """Tear down supervisors and subsystems in shutdown order."""
        # Announce the shutdown on the bus *first*, while the notification engine
        # is still subscribed, so the ``PlatformStopped`` event is delivered.
        self._publish_stopped()
        health = self._health
        if health is not None:
            try:
                health.stop()
            except Exception:  # noqa: BLE001 - teardown must not raise
                logger.exception("error stopping health supervisor")
        processing = self._processing
        if processing is not None:
            try:
                processing.stop_all()
            except Exception:  # noqa: BLE001 - teardown must not raise
                logger.exception("error stopping processing pipelines")
        # Stop the notification engine (unsubscribe + drain its runner) after the
        # last event has been published, before the manager closes the bus /
        # database it depends on.
        notifications = self._notifications
        if notifications is not None:
            try:
                notifications.stop()
            except Exception:  # noqa: BLE001 - teardown must not raise
                logger.exception("error stopping notification engine")
        manager = self._manager
        if manager is not None:
            manager.close()
        self._health = None
        self._processing = None
        self._cameras = None
        self._notifications = None
        self._manager = None

    def _publish_stopped(self) -> None:
        """Publish ``PlatformStopped`` onto the shared bus (best-effort)."""
        manager = self._manager
        if manager is None:
            return
        try:
            manager.event_bus.publish(PlatformStopped(source="runtime"))
        except Exception:  # noqa: BLE001 - shutdown must not raise
            logger.exception("error publishing platform-stopped event")

    def __enter__(self) -> "PlatformRuntime":
        return self.start()

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    # ── Introspection ─────────────────────────────────────────────────────
    @property
    def config(self) -> RuntimeConfig:
        """The configuration this runtime was composed from."""
        return self._config

    @property
    def is_running(self) -> bool:
        """Whether the runtime is started and not closed."""
        return self._started and not self._closed

    def status(self) -> RuntimeStatus:
        """
        Return a top-level snapshot of the running platform.

        Raises:
            RuntimeLifecycleError: The runtime is not running.
        """
        cameras = self.camera_supervisor
        processing = self.processing_supervisor
        health = self.health_supervisor
        camera_list = cameras.list_cameras()
        jobs = processing.list_jobs()
        report = health.latest if health.latest is not None else health.check()
        return RuntimeStatus(
            running=self.is_running,
            cameras_total=len(camera_list),
            cameras_enabled=sum(1 for c in camera_list if c.is_enabled),
            jobs_total=len(jobs),
            jobs_running=len(processing.running_job_ids()),
            health=report,
        )

    def health(self) -> HealthReport:
        """
        Probe and return a fresh :class:`~runtime.models.HealthReport`.

        Raises:
            RuntimeLifecycleError: The runtime is not running.
        """
        return self.health_supervisor.check()

    # ── Subsystem / supervisor accessors ──────────────────────────────────
    @property
    def event_bus(self) -> EventBus:
        """The shared event bus every subsystem is wired to."""
        return self._require_manager().event_bus

    @property
    def platform(self) -> RetailIntelligencePlatform:
        """The wired analytics platform (composition root)."""
        return self._require_manager().platform

    @property
    def processing_container(self) -> ProcessingContainer:
        """The processing container (identity/tenancy/cameras/engine)."""
        return self._require_manager().processing

    @property
    def camera_supervisor(self) -> CameraSupervisor:
        """The camera supervisor."""
        return self._require("camera supervisor", self._cameras)

    @property
    def processing_supervisor(self) -> ProcessingSupervisor:
        """The processing supervisor."""
        return self._require("processing supervisor", self._processing)

    @property
    def health_supervisor(self) -> HealthSupervisor:
        """The health supervisor."""
        return self._require("health supervisor", self._health)

    @property
    def notification_engine(self) -> NotificationEngine:
        """
        The live notification engine.

        Raises:
            RuntimeLifecycleError: The runtime is not running, or notifications
                are disabled (``config.notifications is None``).
        """
        return self._require("notification engine", self._notifications)

    # ── Guards ────────────────────────────────────────────────────────────
    def _require_manager(self) -> RuntimeManager:
        return self._require("runtime manager", self._manager)

    def _require(self, name: str, value: Optional[_T]) -> _T:
        if self._closed:
            raise RuntimeLifecycleError("platform runtime is closed")
        if not self._started or value is None:
            raise RuntimeLifecycleError("platform runtime is not started")
        return value


def build_platform_runtime(
    config: Optional[RuntimeConfig] = None,
    *,
    event_bus: Optional[EventBus] = None,
    start: bool = False,
) -> PlatformRuntime:
    """
    Convenience: construct a :class:`PlatformRuntime`.

    Args:
        config: The composition to build (defaults to all-defaults).
        event_bus: An event bus to wire onto (defaults to an owned bus).
        start: When ``True``, start the runtime before returning it.

    Returns:
        The runtime, started when ``start`` is ``True``.
    """
    runtime = PlatformRuntime(config, event_bus=event_bus)
    if start:
        runtime.start()
    return runtime


__all__ = ["PlatformRuntime", "build_platform_runtime"]
