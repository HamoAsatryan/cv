"""
processing/api/container.py
---------------------------
The Processing API's composition root.

:class:`ProcessingContainer` assembles the Processing REST layer on top of the
Identity/Organizations/Projects/Cameras foundation. It *wraps* an
:class:`~identity_api.container.IdentityContainer` (reusing its long-lived
components — database, token service, clock, and the RBAC registry) and owns the
two long-lived processing collaborators: the shared **event bus** and the
**processing engine** that runs jobs. Per request it builds a session-bound
:class:`~processing.service.ProcessingService` (and a
:class:`~cameras.service.CameraService` for camera lookups during authorization).

There is **no module-level singleton**: the app factory builds exactly one
container and stores it on ``app.state``, so tests inject their own.

Importing this module registers the ``cameras`` and ``processing_jobs`` tables on
the shared metadata, so a single :meth:`create_schema` / Alembic migration
creates them alongside the identity tables. The underlying identity components
are built with a :func:`~processing.permissions.default_processing_registry`, so
the ``processing:*`` (and ``camera:*``) permissions are granted to the built-in
roles for authorization to enforce.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

# Registers the cameras and processing_jobs tables on the shared Base metadata.
import cameras.orm  # noqa: F401
import processing.orm  # noqa: F401
from cameras.factory import build_camera_service
from cameras.service import CameraService
from event_bus import EventBus
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity
from identity_api.container import IdentityContainer, build_container
from local_event_bus import LocalEventBus

from processing.engine import (
    FrameSourceFactory,
    LocalProcessingEngine,
    PipelineFactory,
)
from processing.factory import build_processing_engine, build_processing_service
from processing.permissions import default_processing_registry
from processing.service import ProcessingService

if TYPE_CHECKING:
    from processing.cv.config import CVPipelineConfig

logger = logging.getLogger(__name__)


class ProcessingContainer:
    """
    Assembles the processing service alongside the Identity foundation services.

    Args:
        identity: The wrapped Identity container (owns the database and the
            RBAC-enabled components).
        engine: The long-lived processing engine that runs jobs.
        bus: The event bus every job publishes through.
    """

    def __init__(
        self,
        identity: IdentityContainer,
        *,
        engine: LocalProcessingEngine,
        bus: EventBus,
    ) -> None:
        self._identity = identity
        self._engine = engine
        self._bus = bus

    @property
    def identity(self) -> IdentityContainer:
        """The wrapped Identity container (project/org/user/authorization)."""
        return self._identity

    @property
    def engine(self) -> LocalProcessingEngine:
        """The shared processing engine that owns every live run."""
        return self._engine

    @property
    def event_bus(self) -> EventBus:
        """The shared event bus every job publishes onto."""
        return self._bus

    # ── Schema / lifecycle ────────────────────────────────────────────────
    def create_schema(self) -> None:
        """Create every mapped table, including ``processing_jobs`` (idempotent)."""
        self._identity.create_schema()

    def close(self) -> None:
        """Stop every live run, then dispose of the database connection pool."""
        self._engine.close()
        self._identity.close()

    # ── Per-request service builders ──────────────────────────────────────
    def processing_service(self, session: Session) -> ProcessingService:
        """Build a :class:`ProcessingService` bound to ``session`` and the engine."""
        return build_processing_service(
            session, engine=self._engine, clock=self._identity.clock
        )

    def camera_service(self, session: Session) -> CameraService:
        """Build a :class:`CameraService` bound to ``session`` (for authz lookups)."""
        return build_camera_service(session, clock=self._identity.clock)


def _resolve_engine_factories(
    *,
    use_cv: bool | None,
    cv_config: "CVPipelineConfig | None",
) -> tuple[FrameSourceFactory | None, PipelineFactory | None]:
    """
    Decide whether the engine runs the real CV pipeline or the placeholder.

    The default (``use_cv=None``) is **automatic**: the real Computer Vision
    runtime (OpenCV capture → YOLO → ByteTrack → CV event builder) is wired iff
    its dependency stack is installed, and otherwise the engine gracefully falls
    back to the deterministic placeholder pipeline. ``use_cv=True`` forces CV
    (still degrading to placeholder, with a warning, when the stack is missing);
    ``use_cv=False`` forces the placeholder outright.

    Returns:
        The ``(source_factory, pipeline_factory)`` pair to pass to
        :func:`~processing.factory.build_processing_engine`. ``(None, None)``
        selects the engine's built-in placeholder defaults.
    """
    if use_cv is False:
        return None, None

    # Import-light dependency probe: never triggers the heavy CV imports it
    # guards, so a web-only deployment (no NumPy/OpenCV) resolves cleanly.
    from processing.cv.availability import (
        cv_runtime_available,
        missing_cv_dependencies,
    )

    if not cv_runtime_available():
        if use_cv is True:
            logger.warning(
                "real CV pipeline requested but its dependencies are missing "
                "(%s); falling back to the placeholder pipeline",
                ", ".join(missing_cv_dependencies()),
            )
        else:
            logger.info(
                "CV dependencies not installed (%s); using the placeholder "
                "processing pipeline",
                ", ".join(missing_cv_dependencies()),
            )
        return None, None

    # The stack is present: importing the real factories is safe here.
    from processing.cv.pipeline import build_cv_engine_factories

    factories = build_cv_engine_factories(cv_config)
    logger.info(
        "wiring the real Computer Vision pipeline "
        "(OpenCV → YOLO → ByteTrack → EventBus)"
    )
    return factories.source_factory, factories.pipeline_factory


def build_processing_container(
    config: IdentityConfig | None = None,
    *,
    components: IdentityComponents | None = None,
    event_bus: EventBus | None = None,
    create_schema: bool = True,
    use_cv: bool | None = None,
    cv_config: "CVPipelineConfig | None" = None,
) -> ProcessingContainer:
    """
    Build a :class:`ProcessingContainer`.

    Args:
        config: Identity configuration used to build components when none is
            injected (defaults to :meth:`IdentityConfig.from_env`). The
            components are built with the processing-aware RBAC registry.
        components: Pre-built components to adopt (tests/embedding). When
            supplied, ensure they were built with the processing permissions
            registered (e.g. via
            :func:`~processing.permissions.default_processing_registry`).
        event_bus: An event bus to publish through (defaults to an owned
            in-process :class:`~local_event_bus.LocalEventBus`). Supplying one
            lets the processing engine share the exact bus the platform's
            subsystems subscribe to.
        create_schema: When ``True``, create the database schema immediately
            (convenient for SQLite/dev; production uses Alembic instead).
        use_cv: Selects the processing pipeline. ``None`` (default) auto-detects
            the real CV stack and uses it when available, otherwise falls back
            to the placeholder pipeline. ``True`` forces the real CV pipeline
            (degrading to placeholder if its dependencies are absent); ``False``
            forces the placeholder pipeline.
        cv_config: The :class:`~processing.cv.config.CVPipelineConfig` tuning the
            real CV stages, used only when the CV pipeline is active (defaults to
            an all-defaults config).

    Returns:
        A ready-to-use container.
    """
    resolved_components = (
        components
        if components is not None
        else build_identity(config, permissions=default_processing_registry())
    )
    identity = build_container(
        components=resolved_components, create_schema=create_schema
    )
    bus = event_bus if event_bus is not None else LocalEventBus()
    source_factory, pipeline_factory = _resolve_engine_factories(
        use_cv=use_cv, cv_config=cv_config
    )
    engine = build_processing_engine(
        bus=bus,
        clock=identity.clock,
        source_factory=source_factory,
        pipeline_factory=pipeline_factory,
    )
    return ProcessingContainer(identity, engine=engine, bus=bus)


__all__ = ["ProcessingContainer", "build_processing_container"]
