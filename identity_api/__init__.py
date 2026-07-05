"""
identity_api
-----------
The REST presentation layer for the Identity & Multi-Tenant Foundation.

This is a **separate** FastAPI surface from the frozen analytics ``api`` package
— it imports neither and modifies neither. It exposes authentication,
authorization-gated organization/project management, and user endpoints, wiring
the Identity/Organizations/Projects services through dependency injection with a
per-request unit of work. The container lives on ``app.state`` (no singleton).
"""

from __future__ import annotations

from identity_api.config import IdentityApiSettings
from identity_api.container import IdentityContainer, build_container
from identity_api.factory import create_identity_app

__all__ = [
    "IdentityApiSettings",
    "IdentityContainer",
    "build_container",
    "create_identity_app",
]
