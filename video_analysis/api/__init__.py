"""
video_analysis.api
-------------------
The Video Analysis REST surface.

Exposes the offline video-analysis lifecycle (upload, list, delete, start,
cancel, restart, status, report) as a fully-wired FastAPI application that mounts
the Identity, Processing and Runtime routers too, so a single deployment
authenticates users, manages tenancy and cameras, runs processing jobs, and
analyses uploaded video files end to end through the existing platform.
"""

from __future__ import annotations

from video_analysis.api.factory import create_video_analysis_app

__all__ = ["create_video_analysis_app"]
