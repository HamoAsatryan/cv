"""
runtime/config.py
-----------------
The Runtime layer's single, declarative configuration model.

:class:`RuntimeConfig` describes how to compose the *live* platform. It does not
introduce any new tuning of its own for the frozen subsystems — it simply
carries their existing public configuration objects (a
:class:`~composition.PlatformConfig` for the analytics stack, an
:class:`~identity.config.IdentityConfig` for the identity / tenancy / camera /
processing foundation) plus the handful of runtime-only switches that govern
*supervision* (restore-on-startup, automatic recovery, health cadence).

It contains no business logic, computes nothing, and constructs no subsystem — it
only *describes* the intended composition, so a deployment change is a
configuration change, never a code change (Open/Closed).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from composition import PlatformConfig
from identity.config import IdentityConfig
from notifications.config import NotificationConfig

#: Default cadence (seconds) of the health-supervision monitor loop.
DEFAULT_HEALTH_INTERVAL_SECONDS: float = 5.0


@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    """
    Immutable description of the whole live-platform composition.

    Attributes:
        platform: The analytics stack composition (storage → analytics →
            dashboard → business → recommendation). Defaults to an all-defaults
            :class:`~composition.PlatformConfig`.
        identity: The identity / organizations / projects / cameras / processing
            foundation configuration. ``None`` defers to
            :meth:`~identity.config.IdentityConfig.from_env` at build time.
        restore_cameras: Restore (load) the set of enabled cameras on startup.
        restore_jobs: Reconnect the pipelines of processing jobs that were
            running before the last shutdown, on startup.
        auto_recover: Automatically restart a crashed processing job according to
            its camera's :class:`~cameras.domain.ReconnectPolicy`.
        health_interval_seconds: Seconds between health-supervision passes (and,
            when ``auto_recover`` is on, recovery reconciliation passes). Must be
            positive.
        create_schema: Create the identity/tenancy/camera/processing database
            schema on startup (convenient for SQLite/dev; production uses
            Alembic and would set this ``False``).
        use_cv_pipeline: Selects the processing pipeline the runtime wires into
            its engine. ``None`` (default) auto-detects the real Computer Vision
            stack (OpenCV/Ultralytics/supervision) and uses it when installed,
            gracefully falling back to the deterministic placeholder pipeline
            otherwise. ``True`` forces the real CV pipeline; ``False`` forces the
            placeholder. Ignored when the runtime adopts an externally-built
            processing container (that container already chose its pipeline).
        notifications: The Notification & Automation Platform's configuration.
            When present (the default is an all-defaults
            :class:`~notifications.config.NotificationConfig`), the runtime wires
            an event-driven :class:`~notifications.engine.NotificationEngine`
            onto the shared bus and manages its lifecycle with the platform.
            Set to ``None`` to run the platform with no notification engine (the
            higher-level platform events are still published onto the bus).

    Raises:
        ValueError: ``health_interval_seconds`` is not positive.
    """

    platform: PlatformConfig = field(default_factory=PlatformConfig)
    identity: IdentityConfig | None = None
    restore_cameras: bool = True
    restore_jobs: bool = True
    auto_recover: bool = True
    health_interval_seconds: float = DEFAULT_HEALTH_INTERVAL_SECONDS
    create_schema: bool = True
    use_cv_pipeline: bool | None = None
    notifications: NotificationConfig | None = field(
        default_factory=NotificationConfig
    )

    def __post_init__(self) -> None:
        if self.health_interval_seconds <= 0:
            raise ValueError("health_interval_seconds must be positive")


__all__ = ["RuntimeConfig", "DEFAULT_HEALTH_INTERVAL_SECONDS"]
