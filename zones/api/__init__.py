"""
zones.api
---------
The Zone Management REST layer: a self-contained FastAPI surface that exposes the
zone lifecycle over HTTP with JWT authentication and project-scoped RBAC.

It is a *separate* surface that reuses the Identity and Camera REST layers' public
building blocks (their containers, bearer scheme, current-user/authorization
dependencies, and error handlers) without modifying them, and mounts the Identity
and Camera routers so a deployment offers authentication, tenancy, cameras, and
zones from one app. It never imports or modifies the frozen analytics ``api``
package.
"""

from __future__ import annotations

from zones.api.config import ZoneApiSettings
from zones.api.container import ZoneContainer, build_zone_container
from zones.api.factory import create_zone_app

__all__ = [
    "ZoneApiSettings",
    "ZoneContainer",
    "build_zone_container",
    "create_zone_app",
]
