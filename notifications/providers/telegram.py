"""
notifications/providers/telegram.py
-----------------------------------
The Telegram delivery provider — sends a message via the Telegram Bot API.

Like the webhook provider it is transport-agnostic: it delivers through an
injected :class:`httpx.Client` when one is supplied (tests point it at a local
ASGI stub), otherwise it opens a short-lived client per delivery. The rendered
body's format selects the Bot API ``parse_mode`` (Markdown / HTML / none). Any
non-2xx response, ``ok: false`` payload, or transport error is surfaced as a
:class:`~notifications.errors.DeliveryError`.
"""

from __future__ import annotations

from typing import Any

import httpx

from notifications.config import TelegramConfig
from notifications.domain import (
    NotificationChannel,
    RenderedMessage,
    TemplateFormat,
)
from notifications.errors import DeliveryError
from notifications.ports import NotificationProvider, ProviderInfo

_PARSE_MODES: dict[TemplateFormat, str | None] = {
    TemplateFormat.MARKDOWN: "Markdown",
    TemplateFormat.HTML: "HTML",
    TemplateFormat.PLAIN: None,
}


class TelegramProvider(NotificationProvider):
    """
    Delivers notifications through the Telegram Bot API.

    Args:
        config: The bot token / chat id / API base URL.
        client: An optional pre-built :class:`httpx.Client` to deliver through
            (the caller owns its lifecycle). When ``None``, a client is opened
            and closed per delivery.
    """

    def __init__(
        self, config: TelegramConfig, *, client: httpx.Client | None = None
    ) -> None:
        self._config = config
        self._client = client

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(
            provider_id="telegram",
            channel=NotificationChannel.TELEGRAM,
            description=f"Telegram chat {self._config.chat_id}",
        )

    def _url(self) -> str:
        base = self._config.api_base_url.rstrip("/")
        return f"{base}/bot{self._config.bot_token}/sendMessage"

    def _payload(self, message: RenderedMessage) -> dict[str, Any]:
        text = message.body
        if message.subject:
            text = f"{message.subject}\n{message.body}"
        payload: dict[str, Any] = {"chat_id": self._config.chat_id, "text": text}
        parse_mode = _PARSE_MODES.get(message.body_format)
        if parse_mode is not None:
            payload["parse_mode"] = parse_mode
        return payload

    def deliver(self, message: RenderedMessage) -> str:
        url = self._url()
        payload = self._payload(message)
        try:
            if self._client is not None:
                response = self._client.post(url, json=payload)
            else:
                with httpx.Client(timeout=self._config.timeout_seconds) as client:
                    response = client.post(url, json=payload)
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPError as exc:
            raise DeliveryError(f"telegram delivery failed: {exc}") from exc
        except ValueError as exc:
            raise DeliveryError(
                f"telegram returned a non-JSON response: {exc}"
            ) from exc
        if not isinstance(body, dict) or not body.get("ok", False):
            raise DeliveryError(f"telegram rejected the message: {body!r}")
        return f"sent to chat {self._config.chat_id}"


__all__ = ["TelegramProvider"]
