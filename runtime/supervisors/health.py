"""
runtime/supervisors/health.py
-----------------------------
:class:`HealthSupervisor` — periodic health supervision of the whole platform.

The supervisor probes the five live concerns the milestone calls for — **storage,
analytics, realtime, cameras, processing** — through the frozen subsystems'
public health surfaces, and fuses them into one :class:`~runtime.models.\
HealthReport`. A disabled subsystem is reported as ``UNKNOWN`` (there is nothing
to probe), never as a failure.

It runs a daemon monitor thread that re-checks on a fixed cadence and, after each
pass, invokes any registered *on-check* callbacks. That is the seam the runtime
uses to drive recovery: the :class:`~runtime.supervisors.processing.\
ProcessingSupervisor`'s ``recover_once`` is registered as a callback, so
monitoring (this supervisor) and recovery (the processing supervisor) stay
separate concerns while the health loop paces both.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime

from composition import PlatformLifecycleError, RetailIntelligencePlatform
from event_bus import EventBus
from identity.ports.clock import Clock
from platform_events import (
    CameraHealthChanged,
    ProcessingHealthChanged,
    RuntimeHealthChecked,
)
from storage import HealthStatus

from runtime.models import ComponentHealth, ComponentStatus, HealthReport
from runtime.supervisors.camera import CameraSupervisor
from runtime.supervisors.processing import ProcessingSupervisor

logger = logging.getLogger(__name__)

#: A callback invoked after each health pass (e.g. recovery reconciliation).
OnCheckCallback = Callable[[HealthReport], None]

#: Maps a subsystem's own four-state health name onto :class:`ComponentStatus`.
_HEALTH_STATE_TO_STATUS: dict[str, ComponentStatus] = {
    "healthy": ComponentStatus.HEALTHY,
    "degraded": ComponentStatus.DEGRADED,
    "unhealthy": ComponentStatus.UNHEALTHY,
    "unknown": ComponentStatus.UNKNOWN,
}

#: Roll-up precedence used when reducing many statuses to the worst present.
_SEVERITY: dict[ComponentStatus, int] = {
    ComponentStatus.HEALTHY: 0,
    ComponentStatus.UNKNOWN: 1,
    ComponentStatus.DEGRADED: 2,
    ComponentStatus.UNHEALTHY: 3,
}


class HealthSupervisor:
    """
    Probes and reports platform health, and paces the recovery loop.

    Args:
        platform: The analytics platform (storage / analytics / realtime).
        camera_supervisor: The camera supervisor (camera health).
        processing_supervisor: The processing supervisor (job health).
        clock: The shared time source for report timestamps.
        interval_seconds: Seconds between monitor passes (positive).
        on_check: Callbacks invoked (in order) after each health pass.
        bus: The shared event bus to publish health events onto. ``None`` (the
            default) disables publication (health probing is unaffected). When
            supplied, every pass publishes a
            :class:`~platform_events.RuntimeHealthChecked`, and a camera- or
            processing-component status *transition* publishes a
            :class:`~platform_events.CameraHealthChanged` /
            :class:`~platform_events.ProcessingHealthChanged`.
    """

    def __init__(
        self,
        *,
        platform: RetailIntelligencePlatform,
        camera_supervisor: CameraSupervisor,
        processing_supervisor: ProcessingSupervisor,
        clock: Clock,
        interval_seconds: float,
        on_check: Sequence[OnCheckCallback] = (),
        bus: EventBus | None = None,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        self._platform = platform
        self._cameras = camera_supervisor
        self._processing = processing_supervisor
        self._clock = clock
        self._interval = interval_seconds
        self._on_check = tuple(on_check)
        self._bus = bus

        self._lock = threading.Lock()
        self._latest: HealthReport | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        #: Last observed camera/processing component status (for transitions).
        self._last_camera_status: ComponentStatus | None = None
        self._last_processing_status: ComponentStatus | None = None

    # ── Monitoring lifecycle ──────────────────────────────────────────────
    def start(self) -> None:
        """Start the background monitor thread (idempotent)."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            thread = threading.Thread(
                target=self._loop, name="runtime-health", daemon=True
            )
            self._thread = thread
            thread.start()

    def stop(self) -> None:
        """Stop the background monitor thread (idempotent)."""
        with self._lock:
            thread = self._thread
            self._thread = None
        self._stop.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=self._interval + 1.0)

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            report = self.check()
            for callback in self._on_check:
                try:
                    callback(report)
                except Exception:  # noqa: BLE001 - a callback must not kill the loop
                    logger.exception("health-check callback failed")

    # ── Probing ───────────────────────────────────────────────────────────
    def check(self) -> HealthReport:
        """Probe every component once and store/return the fused report."""
        now = self._clock.now()
        storage = self._check_storage(now)
        components = (
            storage,
            self._check_analytics(now, storage.status),
            self._check_realtime(now),
            self._check_cameras(now),
            self._check_processing(now),
        )
        report = HealthReport(checked_at=now, components=components)
        with self._lock:
            self._latest = report
        self._publish(report)
        return report

    # ── Event publication ─────────────────────────────────────────────────
    def _publish(self, report: HealthReport) -> None:
        """
        Publish the health pass onto the bus (best-effort, never raises).

        Every pass emits a :class:`RuntimeHealthChecked`; a change in the
        camera or processing component's status since the last pass additionally
        emits a :class:`CameraHealthChanged` / :class:`ProcessingHealthChanged`.
        Notification handling is isolated by the bus, so a subscriber failure can
        never break the supervision loop.
        """
        bus = self._bus
        if bus is None:
            return
        try:
            bus.publish(RuntimeHealthChecked(report=report, source="runtime:health"))
        except Exception:  # noqa: BLE001 - supervision must not raise
            logger.exception("failed to publish runtime-health event")

        cameras = report.component("cameras")
        if cameras is not None and cameras.status != self._last_camera_status:
            self._last_camera_status = cameras.status
            self._publish_component(
                bus, CameraHealthChanged(component=cameras, source="runtime:health")
            )

        processing = report.component("processing")
        if (
            processing is not None
            and processing.status != self._last_processing_status
        ):
            self._last_processing_status = processing.status
            self._publish_component(
                bus,
                ProcessingHealthChanged(
                    component=processing, source="runtime:health"
                ),
            )

    @staticmethod
    def _publish_component(
        bus: EventBus, event: CameraHealthChanged | ProcessingHealthChanged
    ) -> None:
        try:
            bus.publish(event)
        except Exception:  # noqa: BLE001 - supervision must not raise
            logger.exception("failed to publish component-health event")

    @property
    def latest(self) -> HealthReport | None:
        """The most recent report, or ``None`` before the first check."""
        with self._lock:
            return self._latest

    # ── Individual probes ─────────────────────────────────────────────────
    def _check_storage(self, now: datetime) -> ComponentHealth:
        try:
            status = self._platform.storage.repository.health_check()
        except PlatformLifecycleError:
            return ComponentHealth(
                "storage", ComponentStatus.UNKNOWN, "storage is disabled", now
            )
        except Exception as exc:  # noqa: BLE001 - normalise to a health status
            return ComponentHealth(
                "storage", ComponentStatus.UNHEALTHY, str(exc), now
            )
        if status is HealthStatus.HEALTHY:
            return ComponentHealth(
                "storage", ComponentStatus.HEALTHY, "backend reachable", now
            )
        return ComponentHealth(
            "storage", ComponentStatus.UNHEALTHY, f"backend {status.value}", now
        )

    def _check_analytics(
        self, now: datetime, storage_status: ComponentStatus
    ) -> ComponentHealth:
        try:
            _ = self._platform.analytics  # access asserts it is wired
        except PlatformLifecycleError:
            return ComponentHealth(
                "analytics", ComponentStatus.UNKNOWN, "analytics is disabled", now
            )
        if storage_status is ComponentStatus.HEALTHY:
            return ComponentHealth(
                "analytics", ComponentStatus.HEALTHY, "reading its store", now
            )
        return ComponentHealth(
            "analytics", ComponentStatus.DEGRADED, "its store is not healthy", now
        )

    def _check_realtime(self, now: datetime) -> ComponentHealth:
        try:
            realtime = self._platform.realtime
        except PlatformLifecycleError:
            return ComponentHealth(
                "realtime", ComponentStatus.UNKNOWN, "realtime is disabled", now
            )
        if realtime.is_running:
            return ComponentHealth(
                "realtime",
                ComponentStatus.HEALTHY,
                "consuming the live stream",
                now,
            )
        return ComponentHealth(
            "realtime", ComponentStatus.DEGRADED, "not consuming events", now
        )

    def _check_cameras(self, now: datetime) -> ComponentHealth:
        try:
            snapshots = self._cameras.health()
        except Exception as exc:  # noqa: BLE001 - normalise to a health status
            return ComponentHealth(
                "cameras", ComponentStatus.UNHEALTHY, str(exc), now
            )
        if not snapshots:
            return ComponentHealth(
                "cameras", ComponentStatus.HEALTHY, "no cameras configured", now
            )
        worst = _worst(
            _HEALTH_STATE_TO_STATUS[snapshot.state.value] for snapshot in snapshots
        )
        return ComponentHealth(
            "cameras", worst, f"{len(snapshots)} camera(s); worst={worst.value}", now
        )

    def _check_processing(self, now: datetime) -> ComponentHealth:
        try:
            snapshots = self._processing.health()
        except Exception as exc:  # noqa: BLE001 - normalise to a health status
            return ComponentHealth(
                "processing", ComponentStatus.UNHEALTHY, str(exc), now
            )
        if not snapshots:
            return ComponentHealth(
                "processing", ComponentStatus.HEALTHY, "no jobs configured", now
            )
        worst = _worst(
            _HEALTH_STATE_TO_STATUS[snapshot.health.value] for snapshot in snapshots
        )
        return ComponentHealth(
            "processing", worst, f"{len(snapshots)} job(s); worst={worst.value}", now
        )


def _worst(statuses: Iterable[ComponentStatus]) -> ComponentStatus:
    """Return the worst status in an iterable (``HEALTHY`` if empty)."""
    worst = ComponentStatus.HEALTHY
    for status in statuses:
        if _SEVERITY[status] > _SEVERITY[worst]:
            worst = status
    return worst


__all__ = ["HealthSupervisor", "OnCheckCallback"]
