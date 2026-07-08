"""
notifications/providers/webhook.py
----------------------------------
The webhook delivery provider — POSTs a JSON payload to a configured endpoint.

The provider is transport-agnostic: it delivers through an injected
:class:`httpx.Client` when one is supplied (which is how tests point it at a
local ASGI application via :class:`httpx.ASGITransport`), otherwise it opens a
short-lived client per delivery. Any non-2xx response or transport error is
surfaced as a :class:`~notifications.errors.DeliveryError` with the low-level
cause preserved.
"""

from __future__ import annotations

from typing import Any

import httpx

from notifications.config import WebhookConfig
from notifications.domain import NotificationChannel, RenderedMessage
from notifications.errors import DeliveryError
from notifications.ports import NotificationProvider, ProviderInfo


class WebhookProvider(NotificationProvider):
    """
    Delivers notifications by POSTing a JSON payload to an HTTP endpoint.

    Args:
        config: The webhook endpoint / headers / timeout.
        client: An optional pre-built :class:`httpx.Client` to deliver through
            (the caller owns its lifecycle). When ``None``, a client is opened
            and closed per delivery.
    """

    def __init__(
        self, config: WebhookConfig, *, client: httpx.Client | None = None
    ) -> None:
        self._config = config
        self._client = client

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            provider_id="webhook",
            channel=NotificationChannel.WEBHOOK,
            description=f"HTTP POST to {self._config.url}",
        )

    def _payload(self, message: RenderedMessage) -> dict[str, Any]:
        return {
            "channel": message.channel.value,
            "subject": message.subject,
            "body": message.body,
            "format": message.body_format.value,
        }

    def deliver(self, message: RenderedMessage) -> str:
        payload = self._payload(message)
        headers = self._config.header_map
        try:
            if self._client is not None:
                response = self._client.post(
                    self._config.url, json=payload, headers=headers
                )
            else:
                with httpx.Client(timeout=self._config.timeout_seconds) as client:
                    response = client.post(
                        self._config.url, json=payload, headers=headers
                    )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise DeliveryError(f"webhook delivery failed: {exc}") from exc
        return f"POST {self._config.url} -> {response.status_code}"


__all__ = ["WebhookProvider"]
