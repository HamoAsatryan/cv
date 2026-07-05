"""
identity_api/container.py
-------------------------
The Identity API's composition root.

:class:`IdentityContainer` is the single place the Identity, Organizations, and
Projects contexts are assembled for the REST layer. It owns the one long-lived
:class:`~identity.factory.IdentityComponents` bundle (database, hasher, token
service, clock, RBAC registry) and turns a request's session into the four
short-lived services the routers use. There is **no module-level singleton** —
the app factory builds exactly one container and stores it on ``app.state``, so
tests can inject their own.

Importing this module registers every ORM model against the shared metadata (by
importing the ``orm`` modules), so a single :meth:`create_schema` /
Alembic migration creates the users, organizations, and projects tables together.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

# Importing the ORM modules registers their tables on the shared Base metadata.
import identity.infrastructure.models  # noqa: F401
import organizations.orm  # noqa: F401
import projects.orm  # noqa: F401
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity
from identity.infrastructure.database import UnitOfWork
from identity.ports.clock import Clock
from identity.services.authentication import AuthenticationService
from identity.services.authorization import AuthorizationService
from identity.services.users import UserService
from organizations.factory import build_organization_service
from organizations.service import OrganizationService
from projects.factory import build_project_service
from projects.service import ProjectService


class IdentityContainer:
    """
    Assembles the Identity/Organizations/Projects services for the REST layer.

    Args:
        components: The long-lived Identity collaborators (owns the database).
    """

    def __init__(self, components: IdentityComponents) -> None:
        self._components = components

    @property
    def components(self) -> IdentityComponents:
        """The underlying long-lived Identity components."""
        return self._components

    @property
    def clock(self) -> Clock:
        """The shared time source."""
        return self._components.clock

    # ── Schema / lifecycle ────────────────────────────────────────────────
    def create_schema(self) -> None:
        """Create every mapped table (idempotent; used outside Alembic)."""
        self._components.database.create_all()

    def unit_of_work(self) -> UnitOfWork:
        """Open a transactional unit of work over a fresh session."""
        return self._components.database.unit_of_work()

    def close(self) -> None:
        """Dispose of the database engine's connection pool."""
        self._components.database.dispose()

    # ── Per-request service builders ──────────────────────────────────────
    def authentication_service(self, session: Session) -> AuthenticationService:
        """Build the authentication service bound to ``session``."""
        return self._components.authentication_service(session)

    def user_service(self, session: Session) -> UserService:
        """Build the user service bound to ``session``."""
        return self._components.user_service(session)

    def authorization_service(self) -> AuthorizationService:
        """Build the session-free authorization service."""
        return self._components.authorization_service()

    def organization_service(self, session: Session) -> OrganizationService:
        """Build the organization service bound to ``session``."""
        return build_organization_service(session, clock=self._components.clock)

    def project_service(self, session: Session) -> ProjectService:
        """Build the project service bound to ``session``."""
        return build_project_service(session, clock=self._components.clock)


def build_container(
    config: IdentityConfig | None = None,
    *,
    components: IdentityComponents | None = None,
    create_schema: bool = True,
) -> IdentityContainer:
    """
    Build an :class:`IdentityContainer`.

    Args:
        config: Identity configuration used to build components when none is
            injected (defaults to :meth:`IdentityConfig.from_env`).
        components: Pre-built components to adopt (tests/embedding).
        create_schema: When ``True``, create the database schema immediately
            (convenient for SQLite/dev; production uses Alembic instead).

    Returns:
        A ready-to-use container.
    """
    resolved = components if components is not None else build_identity(config)
    container = IdentityContainer(resolved)
    if create_schema:
        container.create_schema()
    return container


__all__ = ["IdentityContainer", "build_container"]
