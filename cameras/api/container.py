"""
cameras/api/container.py
------------------------
The Camera API's composition root.

:class:`CameraContainer` assembles the Camera Management REST layer on top of the
Identity/Organizations/Projects foundation. It *wraps* an
:class:`~identity_api.container.IdentityContainer` (reusing its long-lived
components — database, token service, clock, and the RBAC registry) and adds a
per-request :class:`~cameras.service.CameraService` builder. There is **no
module-level singleton**: the app factory builds exactly one container and
stores it on ``app.state``, so tests inject their own.

Importing this module registers the ``cameras`` table on the shared metadata (by
importing :mod:`cameras.orm`), so a single :meth:`create_schema` / Alembic
migration creates the cameras table alongside the identity tables. The
underlying identity components are built with a
:func:`~cameras.permissions.default_camera_registry`, so the ``camera:*``
permissions are granted to the built-in roles for authorization to enforce.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

# Registers the cameras table on the shared Base metadata.
import cameras.orm  # noqa: F401
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity

from cameras.factory import build_camera_service
from cameras.permissions import default_camera_registry
from cameras.service import CameraService
from identity_api.container import IdentityContainer, build_container


class CameraContainer:
    """
    Assembles the camera service alongside the Identity foundation services.

    Args:
        identity: The wrapped Identity container (owns the database and the
            RBAC-enabled components).
    """

    def __init__(self, identity: IdentityContainer) -> None:
        self._identity = identity

    @property
    def identity(self) -> IdentityContainer:
        """The wrapped Identity container (project/org/user/authorization)."""
        return self._identity

    # ── Schema / lifecycle (delegated to the identity container) ──────────
    def create_schema(self) -> None:
        """Create every mapped table, including ``cameras`` (idempotent)."""
        self._identity.create_schema()

    def close(self) -> None:
        """Dispose of the database engine's connection pool."""
        self._identity.close()

    # ── Per-request service builder ───────────────────────────────────────
    def camera_service(self, session: Session) -> CameraService:
        """Build a :class:`~cameras.service.CameraService` bound to ``session``."""
        return build_camera_service(session, clock=self._identity.clock)


def build_camera_container(
    config: IdentityConfig | None = None,
    *,
    components: IdentityComponents | None = None,
    create_schema: bool = True,
) -> CameraContainer:
    """
    Build a :class:`CameraContainer`.

    Args:
        config: Identity configuration used to build components when none is
            injected (defaults to :meth:`IdentityConfig.from_env`). The
            components are built with the camera-aware RBAC registry.
        components: Pre-built components to adopt (tests/embedding). When
            supplied, ensure they were built with the camera permissions
            registered (e.g. via :func:`~cameras.permissions.default_camera_registry`).
        create_schema: When ``True``, create the database schema immediately
            (convenient for SQLite/dev; production uses Alembic instead).

    Returns:
        A ready-to-use container.
    """
    resolved_components = (
        components
        if components is not None
        else build_identity(config, permissions=default_camera_registry())
    )
    identity = build_container(
        components=resolved_components, create_schema=create_schema
    )
    return CameraContainer(identity)


__all__ = ["CameraContainer", "build_camera_container"]
