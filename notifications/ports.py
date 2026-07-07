"""
notifications/ports.py
----------------------
The abstractions the Notification & Automation Platform depends on.

The engine and dispatcher depend only on these ports; concrete adapters
implement them elsewhere (console/webhook/email/telegram providers, a
SQLAlchemy repository, a transactional journal). This keeps the orchestration
free of any SMTP, HTTP, or database dependency (Dependency Inversion, Clean
Architecture).

* :class:`NotificationProvider` — a single delivery channel (the Open/Closed
  seam: a new channel is a new provider, with no engine change).
* :class:`NotificationRepository` — session-bound persistence of the
  :class:`~notifications.domain.Notification` aggregate (used by the REST layer).
* :class:`TemplateRepository` — session-bound persistence of
  :class:`~notifications.templates.NotificationTemplate`.
* :class:`NotificationJournal` — the session-free, transactional seam the
  live engine records through while reacting to bus events at runtime.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from uuid import UUID

from business import Severity

from notifications.domain import (
    Notification,
    NotificationCategory,
    NotificationChannel,
    NotificationStatus,
    RenderedMessage,
)
from notifications.templates import NotificationTemplate


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    """
    Immutable descriptor of a provider's identity and channel.

    Attributes:
        provider_id: Stable, unique identifier within an engine.
        channel: The :class:`NotificationChannel` the provider delivers over.
        description: Human-readable explanation of the provider.
    """

    provider_id: str
    channel: NotificationChannel
    description: str = ""

    def __post_init__(self) -> None:
        if not self.provider_id:
            raise ValueError("provider_id must be a non-empty string")


class NotificationProvider(ABC):
    """
    Abstract delivery channel.

    Subclasses implement :attr:`info` (identity + channel) and :meth:`deliver`
    (transmit one rendered message). A provider is independent: it neither knows
    about other providers nor about the engine, and adding one requires zero
    engine modifications.
    """

    @property
    @abstractmethod
    def info(self) -> ProviderInfo:
        """The provider's immutable identity and channel."""
        raise NotImplementedError

    @property
    def provider_id(self) -> str:
        """The provider's stable identifier (from :attr:`info`)."""
        return self.info.provider_id

    @property
    def channel(self) -> NotificationChannel:
        """The channel this provider delivers over (from :attr:`info`)."""
        return self.info.channel

    @abstractmethod
    def deliver(self, message: RenderedMessage) -> str:
        """
        Deliver ``message`` and return a short success detail.

        Raises:
            DeliveryError: Delivery failed. The originating low-level exception
                should be preserved as ``__cause__``.
        """
        raise NotImplementedError


class NotificationRepository(ABC):
    """Session-bound persistence of the :class:`Notification` aggregate."""

    @abstractmethod
    def add(self, notification: Notification) -> None:
        """Persist a new notification (and its attempts)."""
        raise NotImplementedError

    @abstractmethod
    def update(self, notification: Notification) -> None:
        """Persist mutations to an existing notification (and new attempts)."""
        raise NotImplementedError

    @abstractmethod
    def get(self, notification_id: UUID) -> Optional[Notification]:
        """Return the notification with ``notification_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def list(
        self,
        *,
        status: Optional[NotificationStatus] = None,
        category: Optional[NotificationCategory] = None,
        channel: Optional[NotificationChannel] = None,
        severity: Optional[Severity] = None,
        created_after: Optional[datetime] = None,
        created_before: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Notification]:
        """Return notifications matching the filters, newest first."""
        raise NotImplementedError

    @abstractmethod
    def count(
        self,
        *,
        status: Optional[NotificationStatus] = None,
        category: Optional[NotificationCategory] = None,
        channel: Optional[NotificationChannel] = None,
        severity: Optional[Severity] = None,
        created_after: Optional[datetime] = None,
        created_before: Optional[datetime] = None,
    ) -> int:
        """Return how many notifications match the filters."""
        raise NotImplementedError


class TemplateRepository(ABC):
    """Session-bound persistence of :class:`NotificationTemplate`."""

    @abstractmethod
    def add(self, template: NotificationTemplate) -> None:
        """Persist a new template."""
        raise NotImplementedError

    @abstractmethod
    def get(self, template_id: str) -> Optional[NotificationTemplate]:
        """Return the template with ``template_id``, or ``None``."""
        raise NotImplementedError

    @abstractmethod
    def update(self, template: NotificationTemplate) -> None:
        """Persist mutations to an existing template."""
        raise NotImplementedError

    @abstractmethod
    def remove(self, template_id: str) -> None:
        """Delete the template with ``template_id`` (idempotent)."""
        raise NotImplementedError

    @abstractmethod
    def list(self) -> list[NotificationTemplate]:
        """Return every persisted template, ordered by id."""
        raise NotImplementedError


class NotificationJournal(ABC):
    """
    The session-free, transactional seam the live engine records through.

    Unlike :class:`NotificationRepository` (bound to a request session), the
    journal owns its own transaction per call, so the engine can persist while
    reacting to a bus event on the dispatch thread without a request scope.
    """

    @abstractmethod
    def record(self, notification: Notification) -> None:
        """Persist a freshly-created notification in its own transaction."""
        raise NotImplementedError

    @abstractmethod
    def save(self, notification: Notification) -> None:
        """Persist the current state of a notification in its own transaction."""
        raise NotImplementedError

    @abstractmethod
    def load_templates(self) -> tuple[NotificationTemplate, ...]:
        """Return the persisted operator template overrides (may be empty)."""
        raise NotImplementedError


__all__ = [
    "ProviderInfo",
    "NotificationProvider",
    "NotificationRepository",
    "TemplateRepository",
    "NotificationJournal",
]
