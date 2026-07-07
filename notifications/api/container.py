"""
notifications/api/container.py
------------------------------
The Notification API's composition root.

:class:`NotificationContainer` assembles the Notification Platform REST layer on
top of the Identity/Organizations/Projects foundation. It *wraps* an
:class:`~identity_api.container.IdentityContainer` (reusing its long-lived
components — database, token service, clock, and the RBAC registry) and owns the
single long-lived :class:`~notifications.engine.NotificationEngine` — reused
**exactly as built by the Phase 1 factory** — together with the notification
configuration. Per request it builds session-bound repositories
(:class:`~notifications.repository.SqlNotificationRepository` and
:class:`~notifications.repository.SqlTemplateRepository`).

There is **no module-level singleton**: the app factory builds exactly one
container and stores it on ``app.state``, so tests inject their own.

Importing this module registers the ``notifications``,
``notification_delivery_attempts``, and ``notification_templates`` tables on the
shared metadata (by importing :mod:`notifications.orm`), so a single
:meth:`create_schema` / Alembic migration creates them alongside the identity
tables. The underlying identity components are built with a
:func:`~notifications.api.permissions.default_notification_registry`, so the
``notification:*`` permissions are granted to the built-in roles for
authorization to enforce.

The engine is composed with an
:class:`~notifications.dispatcher.InlineDispatchRunner`: the REST surface only
delivers *synchronously* (the test and retry endpoints), and it never calls
:meth:`~notifications.engine.NotificationEngine.start`, so the engine never
subscribes to the event bus. Runtime event integration is a later phase.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

# Registers the notification tables on the shared Base metadata.
import notifications.orm  # noqa: F401
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity
from identity_api.container import IdentityContainer, build_container
from local_event_bus import LocalEventBus

from notifications.api.permissions import default_notification_registry
from notifications.config import NotificationConfig
from notifications.dispatcher import InlineDispatchRunner
from notifications.engine import NotificationEngine
from notifications.factory import build_notification_engine_over_database
from notifications.repository import (
    SqlNotificationRepository,
    SqlTemplateRepository,
)
from notifications.templates import NotificationTemplate, TemplateLibrary


class NotificationContainer:
    """
    Assembles the notification engine alongside the Identity foundation services.

    Args:
        identity: The wrapped Identity container (owns the database and the
            RBAC-enabled components).
        engine: The long-lived, Phase-1 :class:`NotificationEngine` (composed
            over the identity database).
        config: The notification configuration the engine was built from.
    """

    def __init__(
        self,
        identity: IdentityContainer,
        *,
        engine: NotificationEngine,
        config: NotificationConfig,
    ) -> None:
        self._identity = identity
        self._engine = engine
        self._config = config

    @property
    def identity(self) -> IdentityContainer:
        """The wrapped Identity container (project/org/user/authorization)."""
        return self._identity

    @property
    def engine(self) -> NotificationEngine:
        """The shared notification engine (reused exactly as built in Phase 1)."""
        return self._engine

    @property
    def config(self) -> NotificationConfig:
        """The notification configuration the engine was composed from."""
        return self._config

    # ── Schema / lifecycle (delegated to the identity container) ──────────
    def create_schema(self) -> None:
        """Create every mapped table, including ``notifications`` (idempotent)."""
        self._identity.create_schema()

    def close(self) -> None:
        """Dispose of the database engine's connection pool."""
        self._identity.close()

    # ── Per-request repository builders ───────────────────────────────────
    def notification_repository(
        self, session: Session
    ) -> SqlNotificationRepository:
        """Build a :class:`SqlNotificationRepository` bound to ``session``."""
        return SqlNotificationRepository(session)

    def template_repository(self, session: Session) -> SqlTemplateRepository:
        """Build a :class:`SqlTemplateRepository` bound to ``session``."""
        return SqlTemplateRepository(session)

    def effective_templates(
        self, session: Session
    ) -> tuple[NotificationTemplate, ...]:
        """
        Return the effective template set: the built-in defaults layered with
        any persisted operator overrides (exactly what the engine resolves
        against). Deterministically ordered by template id.
        """
        overrides = tuple(self.template_repository(session).list())
        return TemplateLibrary(overrides).all()


def build_notification_container(
    config: IdentityConfig | None = None,
    *,
    components: IdentityComponents | None = None,
    notification_config: NotificationConfig | None = None,
    create_schema: bool = True,
) -> NotificationContainer:
    """
    Build a :class:`NotificationContainer`.

    Args:
        config: Identity configuration used to build components when none is
            injected (defaults to :meth:`IdentityConfig.from_env`). The
            components are built with the notification-aware RBAC registry.
        components: Pre-built components to adopt (tests/embedding). When
            supplied, ensure they were built with the notification permissions
            registered (e.g. via
            :func:`~notifications.api.permissions.default_notification_registry`).
        notification_config: The :class:`~notifications.config.NotificationConfig`
            the engine is composed from (defaults to an all-defaults config: the
            always-available console provider and the built-in routing table).
        create_schema: When ``True``, create the database schema immediately
            (convenient for SQLite/dev; production uses Alembic instead).

    Returns:
        A ready-to-use container.
    """
    resolved_components = (
        components
        if components is not None
        else build_identity(config, permissions=default_notification_registry())
    )
    identity = build_container(
        components=resolved_components, create_schema=create_schema
    )
    cfg: NotificationConfig = (
        notification_config
        if notification_config is not None
        else NotificationConfig()
    )
    engine = build_notification_engine_over_database(
        bus=LocalEventBus(),
        database=resolved_components.database,
        clock=resolved_components.clock,
        config=cfg,
        runner=InlineDispatchRunner(),
    )
    return NotificationContainer(identity, engine=engine, config=cfg)


__all__ = ["NotificationContainer", "build_notification_container"]
