"""
zones/api/container.py
----------------------
The Zone API's composition root.

:class:`ZoneContainer` assembles the Zone Management REST layer on top of the
Identity / Projects / Camera Management foundation. It *wraps* a
:class:`~cameras.api.container.CameraContainer` (reusing its long-lived
components — database, token service, clock, and the RBAC registry — and the
per-request camera service used to resolve a zone's owning camera for
authorization) and adds a per-request :class:`~zones.service.ZoneService`
builder. There is **no module-level singleton**: the app factory builds exactly
one container and stores it on ``app.state``, so tests inject their own.

Importing this module registers the ``zones`` table on the shared metadata (by
importing :mod:`zones.orm`), so a single :meth:`create_schema` / Alembic
migration creates the zones table alongside the identity and camera tables. The
underlying identity components are built with a
:func:`~zones.permissions.default_zone_registry`, so the ``zone:*`` (and
``camera:*``) permissions are granted to the built-in roles for authorization to
enforce.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from cameras.api.container import CameraContainer
from cameras.service import CameraService
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity
from identity_api.container import IdentityContainer, build_container

# Registers the zones table on the shared Base metadata.
import zones.orm  # noqa: F401
from zones.factory import build_zone_service
from zones.permissions import default_zone_registry
from zones.service import ZoneService


class ZoneContainer:
    """
    Assembles the zone service alongside the Camera and Identity foundation.

    Args:
        cameras: The wrapped Camera container (which itself wraps the Identity
            container that owns the database and the RBAC-enabled components).
    """

    def __init__(self, cameras: CameraContainer) -> None:
        self._cameras = cameras

    @property
    def cameras(self) -> CameraContainer:
        """The wrapped Camera container."""
        return self._cameras

    @property
    def identity(self) -> IdentityContainer:
        """The underlying Identity container (project/org/user/authorization)."""
        return self._cameras.identity

    # ── Schema / lifecycle (delegated to the identity container) ──────────
    def create_schema(self) -> None:
        """Create every mapped table, including ``zones`` (idempotent)."""
        self._cameras.create_schema()

    def close(self) -> None:
        """Dispose of the database engine's connection pool."""
        self._cameras.close()

    # ── Per-request service builders ──────────────────────────────────────
    def zone_service(self, session: Session) -> ZoneService:
        """Build a :class:`~zones.service.ZoneService` bound to ``session``."""
        return build_zone_service(session, clock=self._cameras.identity.clock)

    def camera_service(self, session: Session) -> CameraService:
        """Build the camera service used to resolve a zone's owning camera."""
        return self._cameras.camera_service(session)


def build_zone_container(
    config: IdentityConfig | None = None,
    *,
    components: IdentityComponents | None = None,
    create_schema: bool = True,
) -> ZoneContainer:
    """
    Build a :class:`ZoneContainer`.

    Args:
        config: Identity configuration used to build components when none is
            injected (defaults to :meth:`IdentityConfig.from_env`). The
            components are built with the zone-aware RBAC registry.
        components: Pre-built components to adopt (tests/embedding). When
            supplied, ensure they were built with the zone permissions
            registered (e.g. via :func:`~zones.permissions.default_zone_registry`).
        create_schema: When ``True``, create the database schema immediately
            (convenient for SQLite/dev; production uses Alembic instead).

    Returns:
        A ready-to-use container.
    """
    resolved_components = (
        components
        if components is not None
        else build_identity(config, permissions=default_zone_registry())
    )
    identity = build_container(
        components=resolved_components, create_schema=create_schema
    )
    return ZoneContainer(CameraContainer(identity))


__all__ = ["ZoneContainer", "build_zone_container"]
