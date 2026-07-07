"""
video_analysis/api/container.py
-------------------------------
The Video Analysis API's composition root.

:class:`VideoAnalysisContainer` assembles the Video Analysis REST layer on top of
the whole platform. It owns:

* a :class:`~processing.api.container.ProcessingContainer` (the
  identity/auth/tenancy/camera persistence **and** the processing engine that
  runs the real OpenCV → YOLO → ByteTrack → EventBus pipeline);
* a :class:`~runtime.platform_runtime.PlatformRuntime` that adopts that container
  and, on start, wires the Storage → Analytics → Business → Recommendation →
  Dashboard subsystems onto the *same* event bus — so events produced by an
  offline run are persisted and become queryable for the report;
* the long-lived filesystem video store and OpenCV metadata probe;
* the :class:`~video_analysis.config.VideoAnalysisConfig`.

Per request it builds a session-bound
:class:`~video_analysis.service.VideoAnalysisService`, injecting the shared
engine and a :class:`~video_analysis.gateway.PlatformAnalysisGateway` over the
running platform.

There is **no module-level singleton**: the app factory builds exactly one
container and stores it on ``app.state``, so tests inject their own. Importing
this module registers the ``uploaded_videos`` table on the shared metadata (via
``import video_analysis.orm``), so a single :meth:`create_schema` creates it
alongside the identity/cameras/processing tables. The underlying identity
components are built with a :func:`~video_analysis.permissions.default_video_registry`,
so the ``video:*`` (and ``camera:*`` / ``processing:*``) permissions are granted
to the built-in roles for authorization to enforce.
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

# Registers the uploaded_videos table on the shared Base metadata.
import video_analysis.orm  # noqa: F401
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity
from identity_api.container import IdentityContainer
from processing.api.container import ProcessingContainer, build_processing_container
from processing.cv.config import CVPipelineConfig
from runtime.config import RuntimeConfig
from runtime.platform_runtime import PlatformRuntime

from video_analysis.config import VideoAnalysisConfig
from video_analysis.factory import (
    build_video_analysis_service,
    build_video_file_store,
    build_video_metadata_probe,
)
from video_analysis.gateway import PlatformAnalysisGateway
from video_analysis.permissions import default_video_registry
from video_analysis.ports import VideoFileStore, VideoMetadataProbe
from video_analysis.service import VideoAnalysisService

logger = logging.getLogger(__name__)


class VideoAnalysisContainer:
    """
    Assembles the video-analysis service on top of the processing container and
    the platform runtime.

    Args:
        processing: The wrapped processing container (identity, engine, bus).
        runtime: The platform runtime that wires and owns the read-side platform.
        store: The long-lived filesystem video store.
        probe: The long-lived OpenCV metadata probe.
        config: The video-analysis orchestration configuration.
    """

    def __init__(
        self,
        processing: ProcessingContainer,
        *,
        runtime: PlatformRuntime,
        store: VideoFileStore,
        probe: VideoMetadataProbe,
        config: VideoAnalysisConfig,
    ) -> None:
        self._processing = processing
        self._runtime = runtime
        self._store = store
        self._probe = probe
        self._config = config

    @property
    def identity(self) -> IdentityContainer:
        """The wrapped Identity container (project/org/user/authorization)."""
        return self._processing.identity

    @property
    def processing(self) -> ProcessingContainer:
        """The wrapped processing container (identity/tenancy/cameras/engine)."""
        return self._processing

    @property
    def runtime(self) -> PlatformRuntime:
        """The platform runtime that owns the live read-side platform."""
        return self._runtime

    @property
    def config(self) -> VideoAnalysisConfig:
        """The video-analysis orchestration configuration."""
        return self._config

    # ── Schema / lifecycle ────────────────────────────────────────────────
    def create_schema(self) -> None:
        """Create every mapped table, including ``uploaded_videos`` (idempotent)."""
        self._processing.create_schema()

    def start(self) -> None:
        """Start the platform runtime (wires storage/analytics onto the bus)."""
        self._runtime.start()

    def close(self) -> None:
        """Close the runtime and dispose of the processing container."""
        self._runtime.close()
        self._processing.close()

    # ── Per-request service builder ───────────────────────────────────────
    def video_analysis_service(self, session: Session) -> VideoAnalysisService:
        """Build a :class:`VideoAnalysisService` bound to ``session``."""
        gateway = PlatformAnalysisGateway(self._runtime.platform)
        return build_video_analysis_service(
            session,
            store=self._store,
            probe=self._probe,
            engine=self._processing.engine,
            gateway=gateway,
            clock=self._processing.identity.clock,
            config=self._config,
            bus=self._processing.event_bus,
        )


def build_video_analysis_container(
    config: IdentityConfig | None = None,
    *,
    video_config: VideoAnalysisConfig | None = None,
    runtime_config: RuntimeConfig | None = None,
    components: IdentityComponents | None = None,
    create_schema: bool = True,
    use_cv: bool | None = None,
    cv_config: CVPipelineConfig | None = None,
) -> VideoAnalysisContainer:
    """
    Build a :class:`VideoAnalysisContainer`.

    Args:
        config: Identity configuration used to build components when none is
            injected (defaults to :meth:`IdentityConfig.from_env`). The
            components are built with the video-aware RBAC registry.
        video_config: The video-analysis orchestration configuration (defaults to
            an all-defaults :class:`VideoAnalysisConfig`).
        runtime_config: The runtime composition used to wire the read-side
            platform (defaults to an all-defaults :class:`RuntimeConfig`). Its
            ``platform`` toggles decide which subsystems back the report.
        components: Pre-built identity components to adopt (tests/embedding).
            When supplied, ensure they were built with the video permissions
            registered (e.g. via
            :func:`~video_analysis.permissions.default_video_registry`).
        create_schema: When ``True``, create the database schema immediately.
        use_cv: Selects the processing pipeline (see
            :func:`~processing.api.container.build_processing_container`).
        cv_config: The CV pipeline tuning, used only when the CV pipeline is
            active.

    Returns:
        A ready-to-use container (its runtime not yet started).
    """
    resolved_video_config = (
        video_config if video_config is not None else VideoAnalysisConfig()
    )
    resolved_components = (
        components
        if components is not None
        else build_identity(config, permissions=default_video_registry())
    )
    processing = build_processing_container(
        components=resolved_components,
        create_schema=create_schema,
        use_cv=use_cv,
        cv_config=cv_config,
    )
    runtime = PlatformRuntime(
        runtime_config, processing_container=processing
    )
    store = build_video_file_store(resolved_video_config)
    probe = build_video_metadata_probe()
    return VideoAnalysisContainer(
        processing,
        runtime=runtime,
        store=store,
        probe=probe,
        config=resolved_video_config,
    )


__all__ = ["VideoAnalysisContainer", "build_video_analysis_container"]
