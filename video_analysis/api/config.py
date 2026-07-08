"""
video_analysis/api/config.py
----------------------------
Presentation settings for the Video Analysis REST API.

Mirrors the shape of the processing/camera/identity API settings (frozen Pydantic
v2, built via ``from_env``, no global singleton) but is an entirely separate
surface. It carries only presentation concerns — OpenAPI metadata, the CORS
toggle, and the upload directory / accepted extensions / frame ceiling that shape
the :class:`~video_analysis.config.VideoAnalysisConfig`. Domain configuration
(secrets, database URL) lives in :class:`~identity.config.IdentityConfig`,
injected separately.
"""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field

from video_analysis.config import (
    DEFAULT_MAX_FRAMES,
    DEFAULT_STORAGE_DIR,
    DEFAULT_SUPPORTED_EXTENSIONS,
    VideoAnalysisConfig,
)

#: Version of the Video Analysis REST API contract.
VIDEO_API_VERSION: str = "1.0.0"

DEFAULT_TITLE: str = "Retail Intelligence Video Analysis API"

DEFAULT_DESCRIPTION: str = (
    "The Offline Video Analysis Platform for the Retail Intelligence Platform: "
    "upload a video file (MP4/MOV/AVI) and have it processed through the existing "
    "pipeline (OpenCV → YOLO → ByteTrack → EventBus), then read a finished report "
    "assembled from the Dashboard, Analytics, Business and Recommendation "
    "subsystems. Exposes the upload lifecycle (upload, list, delete, start, "
    "cancel, restart, status, report) with JWT authentication and project-scoped "
    "role-based access control. This surface also mounts the Identity, Processing "
    "and Runtime endpoints so a single deployment offers the whole platform."
)


class VideoAnalysisApiSettings(BaseModel):
    """
    Immutable presentation settings for the Video Analysis API.

    Attributes:
        title: OpenAPI document title.
        version: The API contract version.
        description: OpenAPI description.
        docs_url: Swagger UI path (``None`` disables it).
        redoc_url: ReDoc path (``None`` disables it).
        openapi_url: OpenAPI schema path.
        root_path: ASGI root path when served behind a proxy prefix.
        enable_cors: Whether to enable a permissive CORS middleware.
        storage_dir: Directory uploaded videos are stored under.
        supported_extensions: Accepted lower-case file extensions (incl. dot).
        max_frames: The offline-run frame ceiling (a guard, not a target).
    """

    model_config = ConfigDict(frozen=True)

    title: str = DEFAULT_TITLE
    version: str = Field(default=VIDEO_API_VERSION)
    description: str = DEFAULT_DESCRIPTION
    docs_url: str | None = "/docs"
    redoc_url: str | None = "/redoc"
    openapi_url: str = "/openapi.json"
    root_path: str = ""
    enable_cors: bool = True
    storage_dir: str = DEFAULT_STORAGE_DIR
    supported_extensions: frozenset[str] = Field(
        default_factory=lambda: DEFAULT_SUPPORTED_EXTENSIONS
    )
    max_frames: int = Field(default=DEFAULT_MAX_FRAMES, gt=0)

    def to_video_config(self) -> VideoAnalysisConfig:
        """Project the orchestration knobs onto a domain-side config."""
        return VideoAnalysisConfig(
            storage_dir=self.storage_dir,
            supported_extensions=self.supported_extensions,
            max_frames=self.max_frames,
        )

    @classmethod
    def from_env(
        cls, environ: dict[str, str] | None = None
    ) -> "VideoAnalysisApiSettings":
        """Build settings from environment variables (prefix ``RIP_VIDEO_API_``)."""
        env = environ if environ is not None else dict(os.environ)
        overrides: dict[str, object] = {}
        if "RIP_VIDEO_API_TITLE" in env:
            overrides["title"] = env["RIP_VIDEO_API_TITLE"]
        if "RIP_VIDEO_API_ROOT_PATH" in env:
            overrides["root_path"] = env["RIP_VIDEO_API_ROOT_PATH"]
        if "RIP_VIDEO_API_ENABLE_CORS" in env:
            overrides["enable_cors"] = env[
                "RIP_VIDEO_API_ENABLE_CORS"
            ].strip().lower() in ("1", "true", "yes", "on")
        if "RIP_VIDEO_API_STORAGE_DIR" in env:
            overrides["storage_dir"] = env["RIP_VIDEO_API_STORAGE_DIR"]
        if "RIP_VIDEO_API_MAX_FRAMES" in env:
            overrides["max_frames"] = int(env["RIP_VIDEO_API_MAX_FRAMES"])
        return cls.model_validate(overrides)


__all__ = [
    "VIDEO_API_VERSION",
    "DEFAULT_TITLE",
    "DEFAULT_DESCRIPTION",
    "VideoAnalysisApiSettings",
]
