"""
runtime/api/factory.py
----------------------
The Runtime control-plane application factory.

:func:`create_runtime_app` assembles the apex FastAPI app: it mounts the
Identity, Organizations, Projects and Processing routers **and** the runtime
lifecycle router, so a single deployment authenticates users, manages tenancy and
cameras, runs processing jobs, and supervises the whole live platform.

It owns a long-lived :class:`~processing.api.container.ProcessingContainer` (the
identity/auth/tenancy/camera/processing persistence and the processing engine)
and adopts it into a :class:`~runtime.platform_runtime.PlatformRuntime`. Because
the container is owned by the *app* rather than the runtime, it survives soft
``stop`` / ``restart`` of the runtime — which is exactly what keeps the control
plane authenticable while the live data plane is toggled. A FastAPI *lifespan*
starts the runtime on startup and closes it (and the owned container) on
shutdown. There is no module-level singleton — every call produces an independent
app, so tests inject their own container.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from identity_api.config import IdentityApiSettings
from identity_api.dependencies import STATE_CONTAINER, STATE_SETTINGS
from identity_api.routers import ALL_ROUTERS as IDENTITY_ROUTERS
from processing.api.container import ProcessingContainer, build_processing_container
from processing.api.dependencies import STATE_PROCESSING_CONTAINER
from processing.api.router import router as processing_router

from runtime.api.config import RuntimeApiSettings
from runtime.api.dependencies import STATE_RUNTIME
from runtime.api.errors import register_exception_handlers
from runtime.api.router import router as runtime_router
from runtime.config import RuntimeConfig
from runtime.platform_runtime import PlatformRuntime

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
]


def create_runtime_app(
    *,
    settings: RuntimeApiSettings | None = None,
    runtime_config: RuntimeConfig | None = None,
    container: ProcessingContainer | None = None,
) -> FastAPI:
    """
    Build the fully-wired Runtime control-plane FastAPI application.

    Args:
        settings: Presentation settings (defaults to
            :meth:`RuntimeApiSettings.from_env`).
        runtime_config: The runtime composition (defaults to an all-defaults
            :class:`~runtime.config.RuntimeConfig`). Its ``identity`` and
            ``create_schema`` fields build the owned container when none is
            injected; its ``platform`` and supervision fields drive the runtime.
        container: An already-built processing container to adopt. When supplied,
            the caller owns its lifecycle — the app uses it but does not dispose
            it on shutdown. Intended for tests and embedding.

    Returns:
        A configured :class:`~fastapi.FastAPI` app whose lifespan starts the
        runtime on startup and closes it (and an owned container) on shutdown.
    """
    resolved_settings = (
        settings if settings is not None else RuntimeApiSettings.from_env()
    )
    resolved_config = (
        runtime_config if runtime_config is not None else RuntimeConfig()
    )
    owns_container = container is None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        active_container = (
            container
            if container is not None
            else build_processing_container(
                resolved_config.identity,
                create_schema=resolved_config.create_schema,
                use_cv=resolved_config.use_cv_pipeline,
            )
        )
        runtime = PlatformRuntime(
            resolved_config, processing_container=active_container
        )
        app.state.__setattr__(STATE_CONTAINER, active_container.identity)
        app.state.__setattr__(STATE_PROCESSING_CONTAINER, active_container)
        app.state.__setattr__(STATE_RUNTIME, runtime)
        runtime.start()
        try:
            yield
        finally:
            runtime.close()
            if owns_container:
                active_container.close()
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

    return app


__all__ = ["create_runtime_app", "TAGS_METADATA"]
