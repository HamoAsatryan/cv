"""
notifications/config.py
-----------------------
The Notification & Automation Platform's immutable configuration value objects:
the :class:`RetryConfig` (exponential-backoff policy), the per-provider settings
(:class:`ConsoleConfig`, :class:`WebhookConfig`, :class:`SmtpConfig`,
:class:`TelegramConfig`), the :class:`RoutingConfig` (category → channels), and
the top-level :class:`NotificationConfig` that bundles them.

Every value object is a frozen, slotted dataclass validated in ``__post_init__``,
so an invalid composition fails fast at construction rather than at delivery
time. Providers whose config is ``None`` are simply not built by the factory;
the console provider is always available so routing can always fall back to it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from business import Severity

from notifications.domain import NotificationCategory, NotificationChannel


@dataclass(frozen=True, slots=True)
class RetryConfig:
    """
    The provider retry policy — exponential backoff with a delay ceiling.

    The delay before the retry *after* attempt ``n`` (1-based) is
    ``min(max_delay_seconds, base_delay_seconds * backoff_multiplier**(n-1))``.

    Attributes:
        max_attempts: Total delivery attempts before dead-lettering (>= 1).
        base_delay_seconds: Delay before the first retry.
        backoff_multiplier: Per-retry growth factor (>= 1).
        max_delay_seconds: Upper bound on any single delay.
    """

    max_attempts: int = 3
    base_delay_seconds: float = 0.5
    backoff_multiplier: float = 2.0
    max_delay_seconds: float = 30.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay_seconds < 0:
            raise ValueError("base_delay_seconds must not be negative")
        if self.backoff_multiplier < 1:
            raise ValueError("backoff_multiplier must be >= 1")
        if self.max_delay_seconds < 0:
            raise ValueError("max_delay_seconds must not be negative")

    def delay_before_retry(self, completed_attempts: int) -> float:
        """
        Return the backoff delay (seconds) before the next attempt.

        Args:
            completed_attempts: How many attempts have already been made
                (1 after the first attempt fails, and so on).
        """
        if completed_attempts < 1:
            return 0.0
        delay = self.base_delay_seconds * (
            self.backoff_multiplier ** (completed_attempts - 1)
        )
        return min(self.max_delay_seconds, delay)


@dataclass(frozen=True, slots=True)
class ConsoleConfig:
    """Console provider settings (always available)."""

    #: The logger name the console provider writes through.
    logger_name: str = "notifications.console"


@dataclass(frozen=True, slots=True)
class WebhookConfig:
    """
    Webhook (HTTP POST) provider settings.

    Attributes:
        url: The absolute endpoint the JSON payload is POSTed to.
        headers: Extra request headers (e.g. an auth token).
        timeout_seconds: Per-request timeout.
    """

    url: str
    headers: tuple[tuple[str, str], ...] = ()
    timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not self.url.strip():
            raise ValueError("webhook url must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        object.__setattr__(self, "headers", tuple(self.headers))

    @property
    def header_map(self) -> dict[str, str]:
        """The headers as a plain dict (a fresh copy)."""
        return {key: value for key, value in self.headers}


@dataclass(frozen=True, slots=True)
class SmtpConfig:
    """
    Email (SMTP) provider settings.

    Attributes:
        host: SMTP server host.
        port: SMTP server port.
        sender: The ``From`` address.
        recipients: Default recipient addresses.
        username: SMTP auth username (optional).
        password: SMTP auth password (optional).
        use_tls: Whether to issue ``STARTTLS`` before authenticating.
        timeout_seconds: Connection timeout.
    """

    host: str
    port: int
    sender: str
    recipients: tuple[str, ...]
    username: Optional[str] = None
    password: Optional[str] = None
    use_tls: bool = True
    timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not self.host.strip():
            raise ValueError("smtp host must not be empty")
        if not (0 < self.port < 65536):
            raise ValueError("smtp port must be in (0, 65536)")
        if not self.sender.strip():
            raise ValueError("smtp sender must not be empty")
        object.__setattr__(self, "recipients", tuple(self.recipients))
        if not self.recipients:
            raise ValueError("smtp recipients must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")


@dataclass(frozen=True, slots=True)
class TelegramConfig:
    """
    Telegram Bot API provider settings.

    Attributes:
        bot_token: The Telegram bot token.
        chat_id: The destination chat id.
        api_base_url: The Bot API base URL (overridable for testing).
        timeout_seconds: Per-request timeout.
    """

    bot_token: str
    chat_id: str
    api_base_url: str = "https://api.telegram.org"
    timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not self.bot_token.strip():
            raise ValueError("telegram bot_token must not be empty")
        if not self.chat_id.strip():
            raise ValueError("telegram chat_id must not be empty")
        if not self.api_base_url.strip():
            raise ValueError("telegram api_base_url must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")


def default_routes() -> tuple[tuple[NotificationCategory, tuple[NotificationChannel, ...]], ...]:
    """
    The built-in routing table (the specification's example policies).

    Categories whose channels have no configured provider fall back to the
    always-available console channel at dispatch time.
    """
    return (
        (NotificationCategory.QUEUE_CONGESTION, (NotificationChannel.TELEGRAM,)),
        (NotificationCategory.CAMERA_OFFLINE, (NotificationChannel.EMAIL,)),
        (NotificationCategory.RUNTIME_CRASHED, (NotificationChannel.WEBHOOK,)),
        (
            NotificationCategory.HIGH_SEVERITY_RECOMMENDATION,
            (NotificationChannel.TELEGRAM,),
        ),
        (
            NotificationCategory.VIDEO_ANALYSIS_FINISHED,
            (NotificationChannel.WEBHOOK,),
        ),
        (NotificationCategory.BUSINESS_RULE_FAILURE, (NotificationChannel.CONSOLE,)),
        (
            NotificationCategory.BUSINESS_RULE_TRIGGERED,
            (NotificationChannel.CONSOLE,),
        ),
        (NotificationCategory.RECOMMENDATION, (NotificationChannel.CONSOLE,)),
        (NotificationCategory.RUNTIME_HEALTH, (NotificationChannel.CONSOLE,)),
        (NotificationCategory.PLATFORM_STARTED, (NotificationChannel.CONSOLE,)),
        (NotificationCategory.PLATFORM_STOPPED, (NotificationChannel.CONSOLE,)),
        (NotificationCategory.TEST, (NotificationChannel.CONSOLE,)),
    )


@dataclass(frozen=True, slots=True)
class RoutingConfig:
    """
    The category → channels routing policy.

    Attributes:
        routes: Ordered ``(category, channels)`` pairs.
        min_severity: Notifications below this severity are dropped (the
            platform stays quiet about ``INFO`` noise unless configured
            otherwise).
    """

    routes: tuple[tuple[NotificationCategory, tuple[NotificationChannel, ...]], ...] = (
        field(default_factory=default_routes)
    )
    min_severity: Severity = Severity.INFO

    def __post_init__(self) -> None:
        normalised = tuple(
            (category, tuple(channels)) for category, channels in self.routes
        )
        object.__setattr__(self, "routes", normalised)
        seen: set[NotificationCategory] = set()
        for category, _channels in normalised:
            if category in seen:
                raise ValueError(f"duplicate route for category {category.value!r}")
            seen.add(category)

    def channels_for(
        self, category: NotificationCategory
    ) -> tuple[NotificationChannel, ...]:
        """Return the configured channels for ``category`` (empty if unrouted)."""
        for route_category, channels in self.routes:
            if route_category is category:
                return channels
        return ()


@dataclass(frozen=True, slots=True)
class NotificationConfig:
    """
    The top-level notification-platform configuration.

    Attributes:
        retry: The exponential-backoff retry policy.
        routing: The category → channels routing policy.
        console: Console provider settings (always built).
        webhook: Webhook provider settings, or ``None`` to disable it.
        smtp: Email provider settings, or ``None`` to disable it.
        telegram: Telegram provider settings, or ``None`` to disable it.
    """

    retry: RetryConfig = field(default_factory=RetryConfig)
    routing: RoutingConfig = field(default_factory=RoutingConfig)
    console: ConsoleConfig = field(default_factory=ConsoleConfig)
    webhook: Optional[WebhookConfig] = None
    smtp: Optional[SmtpConfig] = None
    telegram: Optional[TelegramConfig] = None


__all__ = [
    "RetryConfig",
    "ConsoleConfig",
    "WebhookConfig",
    "SmtpConfig",
    "TelegramConfig",
    "RoutingConfig",
    "NotificationConfig",
    "default_routes",
]
