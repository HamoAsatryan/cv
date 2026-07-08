"""
tests/notifications/api/conftest.py
-----------------------------------
Shared fixtures for the Notification Platform REST test suite.

Every fixture wires the **real** stack — real Identity components (Argon2 with
cheap test parameters, real JWT service, in-memory SQLite via SQLAlchemy), the
real Phase-1 :class:`~notifications.engine.NotificationEngine` composed over the
same database, and the real FastAPI app — with no mocks. A
:class:`~tests.identity.conftest.FakeClock` gives deterministic time.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

# Register every ORM model (including the notification tables) on the metadata.
import identity.infrastructure.models  # noqa: F401
import notifications.orm  # noqa: F401
import organizations.orm  # noqa: F401
import projects.orm  # noqa: F401
from business import Severity
from identity.config import IdentityConfig

from notifications.api.config import NotificationApiSettings
from notifications.api.container import (
    NotificationContainer,
    build_notification_container,
)
from notifications.api.factory import create_notification_app
from notifications.domain import (
    DeliveryAttempt,
    DeliveryStatus,
    Notification,
    NotificationCategory,
    NotificationChannel,
    NotificationStatus,
    TemplateFormat,
    new_notification_id,
)


# ── REST-level fixtures ─────────────────────────────────────────────────────
@pytest.fixture
def container() -> Iterator[NotificationContainer]:
    """A real in-memory notification container (schema created)."""
    c = build_notification_container(IdentityConfig.for_testing())
    try:
        yield c
    finally:
        c.close()


@pytest.fixture
def client(container: NotificationContainer) -> Iterator[TestClient]:
    """A TestClient over the notification app backed by the in-memory container."""
    app = create_notification_app(
        settings=NotificationApiSettings(enable_cors=False), container=container
    )
    with TestClient(app) as test_client:
        yield test_client


# ── HTTP helpers ────────────────────────────────────────────────────────────
def auth_headers(access_token: str) -> dict[str, str]:
    """Build a bearer Authorization header."""
    return {"Authorization": f"Bearer {access_token}"}


def register_and_login(
    client: TestClient,
    *,
    email: str,
    password: str = "password123",
    full_name: str = "User",
) -> tuple[str, dict[str, str]]:
    """Register + login a user; return (user_id, bearer headers)."""
    registered = client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert registered.status_code == 201, registered.text
    user_id = str(registered.json()["id"])
    logged_in = client.post(
        "/auth/login", json={"email": email, "password": password}
    )
    assert logged_in.status_code == 200, logged_in.text
    return user_id, auth_headers(logged_in.json()["access_token"])


def create_org(
    client: TestClient, headers: dict[str, str], *, name: str
) -> dict[str, Any]:
    """Create an organization and return its JSON body."""
    response = client.post("/organizations", json={"name": name}, headers=headers)
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def admin_headers(
    client: TestClient, *, email: str = "owner@example.com"
) -> dict[str, str]:
    """
    Register a user and make them an organization admin.

    Creating an organization makes the caller its owner (``ORG_ADMIN``), which is
    granted every ``notification:*`` permission, so the returned headers can
    exercise every notification endpoint.
    """
    _, headers = register_and_login(client, email=email)
    create_org(client, headers, name="Acme Retail")
    return headers


# ── Persistence helper ──────────────────────────────────────────────────────
def seed_notification(
    container: NotificationContainer,
    *,
    status: NotificationStatus = NotificationStatus.FAILED,
    channel: NotificationChannel = NotificationChannel.CONSOLE,
    category: NotificationCategory = NotificationCategory.TEST,
    severity: Severity = Severity.HIGH,
    subject: str = "Seeded subject",
) -> Notification:
    """
    Persist a notification directly through the repository (a test setup seam).

    Writes to the same in-memory database the HTTP requests read, so the seeded
    notification is visible to the API. Defaults to a ``FAILED`` console
    notification carrying one failed attempt, so it is a valid retry target.
    """
    now = container.identity.clock.now()
    has_failed = status in (
        NotificationStatus.FAILED,
        NotificationStatus.DEAD_LETTER,
    )
    attempts: tuple[DeliveryAttempt, ...] = (
        DeliveryAttempt(
            attempt_number=1,
            channel=channel,
            provider_id="console",
            status=(
                DeliveryStatus.FAILURE if has_failed else DeliveryStatus.SUCCESS
            ),
            detail="boom" if has_failed else "ok",
            occurred_at=now,
        ),
    )
    notification = Notification(
        notification_id=new_notification_id(),
        category=category,
        severity=severity,
        channel=channel,
        subject=subject,
        body="Seeded body",
        body_format=TemplateFormat.PLAIN,
        source="tests:seed",
        source_event_type="test.seed",
        status=status,
        retry_count=1 if has_failed else 0,
        metadata=(("title", subject),),
        last_error="boom" if has_failed else None,
        created_at=now,
        updated_at=now,
        delivered_at=None if status is not NotificationStatus.DELIVERED else now,
        attempts=attempts,
    )
    uow = container.identity.unit_of_work()
    try:
        container.notification_repository(uow.session).add(notification)
        uow.commit()
    finally:
        uow.session.close()
    return notification
