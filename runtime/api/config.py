"""
runtime/api/config.py
---------------------
Presentation settings for the Runtime control-plane REST API.

Mirrors the shape of the other API settings (frozen Pydantic v2, built via
``from_env``, no global singleton). It carries only presentation concerns —
OpenAPI metadata and the CORS toggle. Domain configuration lives in
:class:`~runtime.config.RuntimeConfig` (and the identity/platform configs it
carries), injected separately.
"""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field

#: Version of the Runtime REST API contract.
RUNTIME_API_VERSION: str = "1.0.0"

DEFAULT_TITLE: str = "Retail Intelligence Platform Runtime API"

DEFAULT_DESCRIPTION: str = (
    "The live, end-to-end Retail Intelligence Platform. Exposes runtime "
    "lifecycle control (start/stop/restart), a fused status snapshot, and a "
    "platform-wide health report, and mounts the Identity, Organizations, "
    "Projects and Processing endpoints so a single deployment authenticates "
    "users, manages tenancy and cameras, runs processing jobs, and supervises "
    "the whole platform."
)


class RuntimeApiSettings(BaseModel):
    """
    Immutable presentation settings for the Runtime API.

    Attributes:
        title: OpenAPI document title.
        version: The API contract version.
        description: OpenAPI description.
        docs_url: Swagger UI path (``None`` disables it).
        redoc_url: ReDoc path (``None`` disables it).
        openapi_url: OpenAPI schema path.
        root_path: ASGI root path when served behind a proxy prefix.
        enable_cors: Whether to enable a permissive CORS middleware.
    """

    model_config = ConfigDict(frozen=True)

    title: str = DEFAULT_TITLE
    version: str = Field(default=RUNTIME_API_VERSION)
    description: str = DEFAULT_DESCRIPTION
    docs_url: str | None = "/docs"
    redoc_url: str | None = "/redoc"
    openapi_url: str = "/openapi.json"
    root_path: str = ""
    enable_cors: bool = True

    @classmethod
    def from_env(
        cls, environ: dict[str, str] | None = None
    ) -> "RuntimeApiSettings":
        """Build settings from environment variables (prefix ``RIP_RUNTIME_API_``)."""
        env = environ if environ is not None else dict(os.environ)
        overrides: dict[str, object] = {}
        if "RIP_RUNTIME_API_TITLE" in env:
            overrides["title"] = env["RIP_RUNTIME_API_TITLE"]
        if "RIP_RUNTIME_API_ROOT_PATH" in env:
            overrides["root_path"] = env["RIP_RUNTIME_API_ROOT_PATH"]
        if "RIP_RUNTIME_API_ENABLE_CORS" in env:
            overrides["enable_cors"] = env[
                "RIP_RUNTIME_API_ENABLE_CORS"
            ].strip().lower() in ("1", "true", "yes", "on")
        return cls.model_validate(overrides)


__all__ = [
    "RUNTIME_API_VERSION",
    "DEFAULT_TITLE",
    "DEFAULT_DESCRIPTION",
    "RuntimeApiSettings",
]
