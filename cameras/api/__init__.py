"""
cameras.api
-----------
The Camera Management REST layer: a self-contained FastAPI surface that exposes
the camera lifecycle over HTTP with JWT authentication and project-scoped RBAC.

It is a *separate* surface that reuses the Identity REST layer's public building
blocks (its container, bearer scheme, current-user/authorization dependencies,
and error handlers) without modifying them, and mounts the Identity routers so a
deployment offers authentication, tenancy, and cameras from one app. It never
imports or modifies the frozen analytics ``api`` package.
"""

from __future__ import annotations

from cameras.api.config import CameraApiSettings
from cameras.api.container import CameraContainer, build_camera_container
from cameras.api.factory import create_camera_app

__all__ = [
    "CameraApiSettings",
    "CameraContainer",
    "build_camera_container",
    "create_camera_app",
]
