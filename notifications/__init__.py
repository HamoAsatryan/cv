"""
notifications
-------------
Public facade for the Notification & Automation Platform.

The Notification Platform is an event-driven backend subsystem that *reacts* to
the platform's higher-level bus events — a business rule evaluation, a
recommendation report, a runtime / camera / processing health change, a finished
offline video analysis, and platform startup / shutdown — and delivers
notifications through pluggable channels (console, webhook, email, Telegram),
with templated messages, an exponential-backoff retry policy, a dead-letter
queue, and a persisted delivery history.

Dependency direction (Clean Architecture)::

    Business Rules → Recommendation Engine → Notification Platform → Providers

The platform consumes only the *existing outputs* of the upstream layers (it
computes no analytics of its own) and depends on the ``NotificationProvider`` /
``NotificationJournal`` abstractions, never on a concrete SMTP / HTTP / database
type.

Delivered here:

* the *domain* — the :class:`Notification` aggregate, its
  :class:`DeliveryAttempt` history, the channel / category / status enums, the
  :class:`NotificationContext`, and the :class:`NotificationTemplate`;
* the *abstractions* — :class:`NotificationProvider`, :class:`NotificationRepository`,
  :class:`TemplateRepository`, :class:`NotificationJournal`;
* the *engine* and its collaborators — :class:`NotificationEngine`,
  :class:`RoutingPolicy`, :class:`DeliveryDispatcher`;
* the built-in *providers* — console, webhook, email (SMTP), Telegram;
* the *composition* helpers — :func:`build_default_providers`,
  :func:`build_notification_engine`; and
* the domain-typed :class:`NotificationError` hierarchy.
"""

from __future__ import annotations

from notifications.config import (
    ConsoleConfig,
    NotificationConfig,
    RetryConfig,
    RoutingConfig,
    SmtpConfig,
    TelegramConfig,
    WebhookConfig,
    default_routes,
)
from notifications.dispatcher import (
    DeliveryDispatcher,
    DispatchRunner,
    InlineDispatchRunner,
    ThreadedDispatchRunner,
)
from notifications.domain import (
    DeliveryAttempt,
    DeliveryStatus,
    Notification,
    NotificationCategory,
    NotificationChannel,
    NotificationContext,
    NotificationStatus,
    RenderedMessage,
    TemplateFormat,
    new_notification_id,
)
from notifications.engine import NotificationEngine, SUBSCRIBED_EVENT_TYPES
from notifications.errors import (
    DeliveryError,
    NotificationConfigurationError,
    NotificationError,
    NotificationNotFoundError,
    NotificationStateError,
    TemplateError,
    TemplateNotFoundError,
    TemplateRenderError,
)
from notifications.factory import (
    build_default_providers,
    build_notification_engine,
    build_notification_engine_over_database,
)
from notifications.journal import (
    InMemoryNotificationJournal,
    SqlNotificationJournal,
)
from notifications.policy import RoutingPolicy
from notifications.ports import (
    NotificationJournal,
    NotificationProvider,
    NotificationRepository,
    ProviderInfo,
    TemplateRepository,
)
from notifications.providers import (
    ConsoleProvider,
    EmailProvider,
    TelegramProvider,
    WebhookProvider,
)
from notifications.repository import (
    SqlNotificationRepository,
    SqlTemplateRepository,
)
from notifications.templates import (
    DEFAULT_CHANNEL_FORMATS,
    NotificationTemplate,
    TemplateLibrary,
    default_templates,
)
from notifications.translation import NotificationRequest, translate

__all__ = [
    # Domain
    "Notification",
    "DeliveryAttempt",
    "NotificationChannel",
    "NotificationCategory",
    "NotificationStatus",
    "DeliveryStatus",
    "TemplateFormat",
    "NotificationContext",
    "RenderedMessage",
    "new_notification_id",
    # Templates
    "NotificationTemplate",
    "TemplateLibrary",
    "default_templates",
    "DEFAULT_CHANNEL_FORMATS",
    # Abstractions
    "NotificationProvider",
    "NotificationRepository",
    "TemplateRepository",
    "NotificationJournal",
    "ProviderInfo",
    # Engine + collaborators
    "NotificationEngine",
    "SUBSCRIBED_EVENT_TYPES",
    "RoutingPolicy",
    "DeliveryDispatcher",
    "DispatchRunner",
    "InlineDispatchRunner",
    "ThreadedDispatchRunner",
    "NotificationRequest",
    "translate",
    # Providers
    "ConsoleProvider",
    "WebhookProvider",
    "EmailProvider",
    "TelegramProvider",
    # Journals
    "SqlNotificationJournal",
    "InMemoryNotificationJournal",
    # Repositories
    "SqlNotificationRepository",
    "SqlTemplateRepository",
    # Config
    "NotificationConfig",
    "RetryConfig",
    "RoutingConfig",
    "ConsoleConfig",
    "WebhookConfig",
    "SmtpConfig",
    "TelegramConfig",
    "default_routes",
    # Factories
    "build_default_providers",
    "build_notification_engine",
    "build_notification_engine_over_database",
    # Errors
    "NotificationError",
    "NotificationConfigurationError",
    "NotificationNotFoundError",
    "NotificationStateError",
    "TemplateError",
    "TemplateNotFoundError",
    "TemplateRenderError",
    "DeliveryError",
]
