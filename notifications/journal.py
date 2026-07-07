"""
notifications/journal.py
------------------------
The transactional journal the live engine records notifications through.

Unlike the request-scoped :class:`~notifications.repository.SqlNotificationRepository`,
:class:`SqlNotificationJournal` owns a :class:`~identity.infrastructure.database.Database`
and opens a fresh :class:`~identity.infrastructure.database.UnitOfWork` per call.
This lets the engine persist a notification's lifecycle while reacting to a bus
event on the dispatch (or a background worker) thread, with no ambient request
session — each write is its own atomic, committed transaction.
"""

from __future__ import annotations

from identity.infrastructure.database import Database

from notifications.domain import Notification
from notifications.ports import NotificationJournal
from notifications.repository import (
    SqlNotificationRepository,
    SqlTemplateRepository,
)
from notifications.templates import NotificationTemplate


class SqlNotificationJournal(NotificationJournal):
    """A :class:`~identity.infrastructure.database.Database`-backed journal."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def record(self, notification: Notification) -> None:
        with self._database.unit_of_work() as uow:
            SqlNotificationRepository(uow.session).add(notification)

    def save(self, notification: Notification) -> None:
        with self._database.unit_of_work() as uow:
            SqlNotificationRepository(uow.session).update(notification)

    def load_templates(self) -> tuple[NotificationTemplate, ...]:
        with self._database.unit_of_work() as uow:
            return tuple(SqlTemplateRepository(uow.session).list())


class InMemoryNotificationJournal(NotificationJournal):
    """
    A dependency-free journal that keeps notifications in memory.

    Useful for unit tests and for embedding the engine without a database. It
    preserves insertion identity by notification id and applies updates in place.
    """

    def __init__(
        self, templates: tuple[NotificationTemplate, ...] = ()
    ) -> None:
        self._notifications: dict[str, Notification] = {}
        self._templates = templates

    def record(self, notification: Notification) -> None:
        self._notifications[str(notification.notification_id)] = notification

    def save(self, notification: Notification) -> None:
        self._notifications[str(notification.notification_id)] = notification

    def load_templates(self) -> tuple[NotificationTemplate, ...]:
        return self._templates

    def all(self) -> tuple[Notification, ...]:
        """Return every recorded notification (test/introspection helper)."""
        return tuple(self._notifications.values())


__all__ = ["SqlNotificationJournal", "InMemoryNotificationJournal"]
