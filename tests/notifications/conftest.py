"""
tests/notifications/conftest.py
-------------------------------
Shared fixtures and test doubles for the Notification & Automation Platform
suite.

The philosophy mirrors the rest of the codebase: wire the **real** engine,
dispatcher, policy, templates, and persistence, and only substitute the truly
external edges — SMTP (an in-memory fake), the Telegram Bot API and webhook
endpoints (local ASGI apps reached through :class:`httpx.ASGITransport`), and
the wall clock (a controllable :class:`FakeClock`). Dispatch runs inline and
retry sleeps are a no-op so every test is deterministic and instant.
"""

from __future__ import annotations

from collections.abc import Iterator
from email.message import EmailMessage

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

# Register the notification tables on the shared metadata.
import notifications.orm  # noqa: F401
from identity.infrastructure.database import Database
from local_event_bus import LocalEventBus

from notifications.domain import (
    NotificationChannel,
    RenderedMessage,
)
from notifications.journal import InMemoryNotificationJournal, SqlNotificationJournal
from notifications.ports import NotificationProvider, ProviderInfo
from tests.identity.conftest import FakeClock


# ── Test-double providers ───────────────────────────────────────────────────
class RecordingProvider(NotificationProvider):
    """A provider that records delivered messages and always succeeds."""

    def __init__(self, channel: NotificationChannel, provider_id: str) -> None:
        self._channel = channel
        self._provider_id = provider_id
        self.delivered: list[RenderedMessage] = []

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(provider_id=self._provider_id, channel=self._channel)

    def deliver(self, message: RenderedMessage) -> str:
        self.delivered.append(message)
        return f"recorded ({len(self.delivered)})"


class FlakyProvider(NotificationProvider):
    """Fails its first ``fail_times`` deliveries, then succeeds."""

    def __init__(
        self,
        channel: NotificationChannel = NotificationChannel.CONSOLE,
        *,
        fail_times: int,
    ) -> None:
        from notifications.errors import DeliveryError

        self._channel = channel
        self._fail_times = fail_times
        self._error = DeliveryError
        self.calls = 0

    @property
    def info(self) -> ProviderInfo:
        return ProviderInfo(provider_id="flaky", channel=self._channel)

    def deliver(self, message: RenderedMessage) -> str:
        self.calls += 1
        if self.calls <= self._fail_times:
            raise self._error(f"boom {self.calls}")
        return "ok"


# ── Fake SMTP ───────────────────────────────────────────────────────────────
class FakeSMTP:
    """An in-memory stand-in for :class:`smtplib.SMTP`."""

    def __init__(self) -> None:
        self.started_tls = False
        self.logged_in: tuple[str, str] | None = None
        self.sent: list[EmailMessage] = []
        self.quit_called = False

    def starttls(self) -> None:
        self.started_tls = True

    def login(self, username: str, password: str) -> None:
        self.logged_in = (username, password)

    def send_message(self, message: EmailMessage) -> None:
        self.sent.append(message)

    def quit(self) -> None:
        self.quit_called = True


# ── Local ASGI endpoints (webhook + telegram) ────────────────────────────────
def build_webhook_app(sink: list[dict[str, object]]) -> FastAPI:
    """A tiny ASGI app that records every posted webhook payload."""
    app = FastAPI()

    @app.post("/hook")
    async def hook(request: Request) -> dict[str, str]:
        sink.append(await request.json())
        return {"status": "ok"}

    @app.post("/fail")
    async def fail() -> dict[str, str]:
        from fastapi import HTTPException

        raise HTTPException(status_code=500, detail="nope")

    return app


def build_telegram_app(
    sink: list[dict[str, object]], *, ok: bool = True
) -> FastAPI:
    """A tiny ASGI app emulating the Telegram Bot API ``sendMessage``."""
    app = FastAPI()

    @app.post("/bot{token}/sendMessage")
    async def send_message(token: str, request: Request) -> dict[str, object]:
        sink.append(await request.json())
        return {"ok": ok, "result": {"message_id": 1}}

    return app


def asgi_client(app: FastAPI, base_url: str) -> httpx.Client:
    """
    Build a synchronous ``httpx.Client`` that routes to a local ASGI ``app``.

    FastAPI's :class:`TestClient` is an ``httpx.Client`` backed by a transport
    that runs the ASGI app in-process, so it can be injected directly into the
    webhook / Telegram providers without touching the network.
    """
    return TestClient(app, base_url=base_url)


# ── Core fixtures ─────────────────────────────────────────────────────────
@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def bus() -> LocalEventBus:
    return LocalEventBus()


@pytest.fixture
def database() -> Iterator[Database]:
    db = Database("sqlite+pysqlite:///:memory:")
    db.create_all()
    try:
        yield db
    finally:
        db.dispose()


@pytest.fixture
def sql_journal(database: Database) -> SqlNotificationJournal:
    return SqlNotificationJournal(database)


@pytest.fixture
def mem_journal() -> InMemoryNotificationJournal:
    return InMemoryNotificationJournal()


@pytest.fixture
def no_sleep() -> object:
    def _sleep(_seconds: float) -> None:
        return None

    return _sleep
