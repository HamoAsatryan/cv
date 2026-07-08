"""
video_analysis/api/app.py
-------------------------
The Video Analysis API ASGI entry point.

Exposes a module-level ``app`` for serving with an ASGI server::

    uvicorn video_analysis.api.app:app --host 0.0.0.0 --port 8004

The container (its database schema and platform runtime) is built and started on
startup from the environment: set at least ``RIP_IDENTITY_JWT_SECRET`` (and
optionally ``RIP_IDENTITY_DATABASE_URL`` to point at PostgreSQL, and
``RIP_VIDEO_API_STORAGE_DIR`` to choose the upload directory). Building the
container is deferred to the FastAPI lifespan, so importing this module never
touches the environment or a database.
"""

from __future__ import annotations

from fastapi import FastAPI

from video_analysis.api.factory import create_video_analysis_app

#: The ASGI application served in production.
app: FastAPI = create_video_analysis_app()

__all__ = ["app"]
