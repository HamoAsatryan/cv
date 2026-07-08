"""
video_analysis/api/factory.py
-----------------------------
The Video Analysis API application factory.

:func:`create_video_analysis_app` assembles the apex FastAPI app for the whole
platform *plus* offline video analysis: it mounts the Identity, Organizations,
Projects, Processing and Runtime routers **and** the video-analysis router, so a
single deployment authenticates users, manages tenancy and cameras, runs
processing jobs, supervises the live platform, and analyses uploaded video files
end to end.

It owns a long-lived :class:`~video_analysis.api.container.VideoAnalysisContainer`
(which itself owns the processing container, the platform runtime, the video
store and the metadata probe) through a FastAPI *lifespan*: the container is
built (and its schema created) and its runtime started on startup, and closed on
shutdown. There is no module-level singleton — every call produces an independent
app, so tests inject their own container.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from identity.config import IdentityConfig
from identity_api.config import IdentityApiSettings
from identity_api.dependencies import STATE_CONTAINER, STATE_SETTINGS
from identity_api.routers import ALL_ROUTERS as IDENTITY_ROUTERS
from processing.api.dependencies import STATE_PROCESSING_CONTAINER
from processing.api.router import router as processing_router
from runtime.api.dependencies import STATE_RUNTIME
from runtime.api.router import router as runtime_router
from runtime.config import RuntimeConfig

from video_analysis.api.config import VideoAnalysisApiSettings
from video_analysis.api.container import (
    VideoAnalysisContainer,
    build_video_analysis_container,
)
from video_analysis.api.dependencies import STATE_VIDEO_CONTAINER
from video_analysis.api.errors import register_exception_handlers
from video_analysis.api.router import router as video_router

#: OpenAPI tag descriptions surfaced in the generated documentation.
TAGS_METADATA: list[dict[str, str]] = [
    {"name": "auth", "description": "Registration, login, logout, token refresh."},
    {"name": "users", "description": "The authenticated user's own profile."},
    {"name": "organizations", "description": "Organizations (tenants) and members."},
    {"name": "projects", "description": "Projects within an organization and members."},
    {
        "name": "processing",
        "description": "Processing jobs bridging cameras to the Event System.",
    },
    {
        "name": "runtime",
        "description": (
            "Live-platform lifecycle control (start/stop/restart), status, and "
            "a platform-wide health report."
        ),
    },
    {
        "name": "videos",
        "description": (
            "Offline video analysis: upload a file, process it through the real "
            "pipeline, and read a finished report."
        ),
    },
]


def create_video_analysis_app(
    *,
    settings: VideoAnalysisApiSettings | None = None,
    runtime_config: RuntimeConfig | None = None,
    config: IdentityConfig | None = None,
    container: VideoAnalysisContainer | None = None,
) -> FastAPI:
    """
    Build the fully-wired Video Analysis FastAPI application.

    Args:
        settings: Presentation settings (defaults to
            :meth:`VideoAnalysisApiSettings.from_env`). Its ``storage_dir`` /
            ``supported_extensions`` / ``max_frames`` shape an owned container's
            :class:`~video_analysis.config.VideoAnalysisConfig`.
        runtime_config: The runtime composition used to wire the read-side
            platform (defaults to an all-defaults :class:`RuntimeConfig`).
        config: Identity configuration used to build and *own* a container when
            none is injected (defaults to :meth:`IdentityConfig.from_env`).
        container: An already-built video-analysis container to adopt. When
            supplied, the caller owns its lifecycle — the app uses it but does
            not dispose it on shutdown. Intended for tests and embedding.

    Returns:
        A configured :class:`~fastapi.FastAPI` app whose lifespan builds the
        container and starts its runtime on startup and disposes an owned
        container on shutdown.
    """
    resolved_settings = (
        settings if settings is not None else VideoAnalysisApiSettings.from_env()
    )
    resolved_runtime_config = (
        runtime_config if runtime_config is not None else RuntimeConfig()
    )
    owns_container = container is None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        active = (
            container
            if container is not None
            else build_video_analysis_container(
                config,
                video_config=resolved_settings.to_video_config(),
                runtime_config=resolved_runtime_config,
                use_cv=resolved_runtime_config.use_cv_pipeline,
            )
        )
        app.state.__setattr__(STATE_VIDEO_CONTAINER, active)
        app.state.__setattr__(STATE_PROCESSING_CONTAINER, active.processing)
        app.state.__setattr__(STATE_CONTAINER, active.identity)
        app.state.__setattr__(STATE_RUNTIME, active.runtime)
        active.start()
        try:
            yield
        finally:
            if owns_container:
                active.close()
            app.state.__setattr__(STATE_VIDEO_CONTAINER, None)
            app.state.__setattr__(STATE_RUNTIME, None)
            app.state.__setattr__(STATE_PROCESSING_CONTAINER, None)
            app.state.__setattr__(STATE_CONTAINER, None)

    app = FastAPI(
        title=resolved_settings.title,
        version=resolved_settings.version,
        description=resolved_settings.description,
        docs_url=resolved_settings.docs_url,
        redoc_url=resolved_settings.redoc_url,
        openapi_url=resolved_settings.openapi_url,
        root_path=resolved_settings.root_path,
        openapi_tags=TAGS_METADATA,
        lifespan=lifespan,
    )

    # The mounted identity dependencies read their own presentation settings.
    app.state.__setattr__(STATE_SETTINGS, IdentityApiSettings())

    if resolved_settings.enable_cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    register_exception_handlers(app)

    for identity_router in IDENTITY_ROUTERS:
        app.include_router(identity_router)
    app.include_router(processing_router)
    app.include_router(runtime_router)
    app.include_router(video_router)

    return app


__all__ = ["create_video_analysis_app", "TAGS_METADATA"]
