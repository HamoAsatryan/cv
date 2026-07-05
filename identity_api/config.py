"""
identity_api/config.py
----------------------
Presentation settings for the Identity REST API.

Mirrors the analytics API's ``ApiSettings`` shape (frozen Pydantic v2, built via
``from_env`` with no global singleton) but is an entirely separate surface: this
package never imports or modifies the frozen ``api`` package. It carries only
presentation concerns — the OpenAPI metadata and the CORS toggle. The Identity
*domain* configuration (secrets, token lifetimes, database URL) lives in
:class:`~identity.config.IdentityConfig`, injected separately.
"""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field

#: Version of the Identity REST API contract.
IDENTITY_API_VERSION: str = "1.0.0"

DEFAULT_TITLE: str = "Retail Intelligence Identity API"

DEFAULT_DESCRIPTION: str = (
    "Authentication, authorization (RBAC), organizations, projects, and user "
    "management for the Retail Intelligence Platform. This is the Identity & "
    "Multi-Tenant Foundation — a layer separate from the analytics platform "
    "API. It issues JWT access tokens and rotating refresh tokens, enforces "
    "role-based access control, and manages the tenant hierarchy of "
    "organizations and their projects."
)


class IdentityApiSettings(BaseModel):
    """
    Immutable presentation settings for the Identity API.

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
    version: str = Field(default=IDENTITY_API_VERSION)
    description: str = DEFAULT_DESCRIPTION
    docs_url: str | None = "/docs"
    redoc_url: str | None = "/redoc"
    openapi_url: str = "/openapi.json"
    root_path: str = ""
    enable_cors: bool = True

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "IdentityApiSettings":
        """Build settings from environment variables (prefix ``RIP_IDENTITY_API_``)."""
        env = environ if environ is not None else dict(os.environ)
        overrides: dict[str, object] = {}
        if "RIP_IDENTITY_API_TITLE" in env:
            overrides["title"] = env["RIP_IDENTITY_API_TITLE"]
        if "RIP_IDENTITY_API_ROOT_PATH" in env:
            overrides["root_path"] = env["RIP_IDENTITY_API_ROOT_PATH"]
        if "RIP_IDENTITY_API_ENABLE_CORS" in env:
            overrides["enable_cors"] = env[
                "RIP_IDENTITY_API_ENABLE_CORS"
            ].strip().lower() in ("1", "true", "yes", "on")
        return cls.model_validate(overrides)


__all__ = [
    "IDENTITY_API_VERSION",
    "DEFAULT_TITLE",
    "DEFAULT_DESCRIPTION",
    "IdentityApiSettings",
]
