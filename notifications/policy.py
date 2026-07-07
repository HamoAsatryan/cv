"""
notifications/policy.py
-----------------------
The routing policy — the seam that maps a
:class:`~notifications.domain.NotificationCategory` (and its severity) onto the
concrete :class:`~notifications.ports.NotificationProvider` instances that
should deliver it.

Routing is data-driven (see :class:`~notifications.config.RoutingConfig`): a new
policy is a configuration change, not a code change. A category routed to a
channel whose provider is not configured degrades gracefully to the
always-available console provider, so an event is never silently dropped for
lack of a provider.
"""

from __future__ import annotations

from collections.abc import Mapping

from business import Severity

from notifications.config import RoutingConfig
from notifications.domain import NotificationCategory, NotificationChannel
from notifications.ports import NotificationProvider


class RoutingPolicy:
    """
    Resolves the providers a category should be delivered through.

    Args:
        config: The routing table + minimum severity.
        providers: The available providers, keyed by channel.
    """

    def __init__(
        self,
        config: RoutingConfig,
        providers: Mapping[NotificationChannel, NotificationProvider],
    ) -> None:
        self._config = config
        self._providers = dict(providers)

    @property
    def config(self) -> RoutingConfig:
        """The routing configuration this policy was built from."""
        return self._config

    def should_notify(self, severity: Severity) -> bool:
        """Whether ``severity`` clears the configured minimum severity."""
        return severity.is_at_least(self._config.min_severity)

    def providers_for(
        self, category: NotificationCategory
    ) -> tuple[NotificationProvider, ...]:
        """
        Return the providers ``category`` routes to, in configured order.

        Channels without a configured provider are skipped; if that leaves no
        provider at all, the console provider is used as a fallback when
        available.
        """
        resolved: list[NotificationProvider] = []
        for channel in self._config.channels_for(category):
            provider = self._providers.get(channel)
            if provider is not None:
                resolved.append(provider)
        if not resolved:
            fallback = self._providers.get(NotificationChannel.CONSOLE)
            if fallback is not None:
                resolved.append(fallback)
        return tuple(resolved)


__all__ = ["RoutingPolicy"]
