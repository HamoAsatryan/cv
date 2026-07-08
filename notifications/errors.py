"""
notifications/errors.py
-----------------------
The Notification & Automation Platform's domain-typed exception hierarchy.

Every failure raised inside the notifications subsystem is a subclass of
:class:`NotificationError`, so the presentation layer can catch one base type
and map each variant onto the right HTTP status without ever seeing a raw
SMTP, HTTP, SQLAlchemy, or template exception (Dependency Inversion, Clean
Architecture).

Hierarchy::

    NotificationError                    (base — all notification failures)
    ├── NotificationConfigurationError   (invalid engine / provider wiring)
    ├── NotificationNotFoundError        (no such persisted notification)
    ├── NotificationStateError           (illegal lifecycle transition, e.g. retry)
    ├── TemplateError                    (base — template failures)
    │   ├── TemplateNotFoundError        (no template for a channel/category)
    │   └── TemplateRenderError          (a template failed to render)
    └── DeliveryError                    (a provider failed to deliver a message)
"""

from __future__ import annotations


class NotificationError(Exception):
    """Base class for every failure raised by the notifications subsystem."""


class NotificationConfigurationError(NotificationError):
    """The engine, a provider, or a policy was wired or configured invalidly."""


class NotificationNotFoundError(NotificationError):
    """No persisted notification matched the supplied identifier."""


class NotificationStateError(NotificationError):
    """
    A notification could not undergo a requested lifecycle transition.

    Raised, for example, when a caller asks to retry a notification that has
    already been delivered — a conflict with the aggregate's current state.
    """


class TemplateError(NotificationError):
    """Base class for notification-template failures."""


class TemplateNotFoundError(TemplateError):
    """No template could be resolved for the requested channel / category."""


class TemplateRenderError(TemplateError):
    """A notification template could not be rendered from its context."""


class DeliveryError(NotificationError):
    """
    A provider failed to deliver a rendered message.

    The originating low-level exception (SMTP, HTTP, socket) is preserved as
    ``__cause__`` so it is available for logging without leaking to the caller.
    """


__all__ = [
    "NotificationError",
    "NotificationConfigurationError",
    "NotificationNotFoundError",
    "NotificationStateError",
    "TemplateError",
    "TemplateNotFoundError",
    "TemplateRenderError",
    "DeliveryError",
]
