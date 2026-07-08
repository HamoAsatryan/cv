"""
tests/notifications/api/test_notifications_api.py
-------------------------------------------------
Behavioural tests for the Notification Platform REST API: listing, details,
delivery attempts, retry, the test-notification endpoint, provider and template
listing, plus the authentication / authorization / validation / not-found edges.
"""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from notifications.api.container import NotificationContainer
from notifications.domain import NotificationStatus
from tests.notifications.api.conftest import (
    admin_headers,
    register_and_login,
    seed_notification,
)


# ── Listing ─────────────────────────────────────────────────────────────────
def test_list_notifications_returns_seeded_history(
    client: TestClient, container: NotificationContainer
) -> None:
    headers = admin_headers(client)
    seed_notification(container, subject="First")
    seed_notification(container, subject="Second")

    response = client.get("/notifications", headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 100
    assert body["offset"] == 0
    assert len(body["items"]) == 2
    subjects = {item["subject"] for item in body["items"]}
    assert subjects == {"First", "Second"}


def test_list_notifications_filters_by_status(
    client: TestClient, container: NotificationContainer
) -> None:
    headers = admin_headers(client)
    seed_notification(container, status=NotificationStatus.FAILED)
    seed_notification(container, status=NotificationStatus.DELIVERED)

    response = client.get(
        "/notifications", params={"status": "failed"}, headers=headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["status"] == "failed"


def test_list_notifications_paginates(
    client: TestClient, container: NotificationContainer
) -> None:
    headers = admin_headers(client)
    for i in range(3):
        seed_notification(container, subject=f"N{i}")

    response = client.get(
        "/notifications", params={"limit": 1, "offset": 0}, headers=headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 1


# ── Details + attempts ──────────────────────────────────────────────────────
def test_get_notification_details(
    client: TestClient, container: NotificationContainer
) -> None:
    headers = admin_headers(client)
    seeded = seed_notification(container, subject="Detail me")

    response = client.get(
        f"/notifications/{seeded.notification_id}", headers=headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == str(seeded.notification_id)
    assert body["subject"] == "Detail me"
    assert body["status"] == "failed"
    assert body["metadata"] == {"title": "Detail me"}


def test_list_delivery_attempts(
    client: TestClient, container: NotificationContainer
) -> None:
    headers = admin_headers(client)
    seeded = seed_notification(container)

    response = client.get(
        f"/notifications/{seeded.notification_id}/attempts", headers=headers
    )

    assert response.status_code == 200, response.text
    attempts = response.json()
    assert len(attempts) == 1
    assert attempts[0]["attempt_number"] == 1
    assert attempts[0]["status"] == "failure"
    assert attempts[0]["is_success"] is False


# ── Retry ───────────────────────────────────────────────────────────────────
def test_retry_failed_notification_delivers(
    client: TestClient, container: NotificationContainer
) -> None:
    headers = admin_headers(client)
    seeded = seed_notification(container, status=NotificationStatus.FAILED)

    response = client.post(
        f"/notifications/{seeded.notification_id}/retry", headers=headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    # The console provider always succeeds, so a retry reaches DELIVERED.
    assert body["status"] == "delivered"
    assert body["is_delivered"] is True
    assert body["id"] == str(seeded.notification_id)


def test_retry_delivered_notification_conflicts(
    client: TestClient, container: NotificationContainer
) -> None:
    headers = admin_headers(client)
    seeded = seed_notification(container, status=NotificationStatus.DELIVERED)

    response = client.post(
        f"/notifications/{seeded.notification_id}/retry", headers=headers
    )

    assert response.status_code == 409, response.text
    assert response.json()["status_code"] == 409


def test_retry_unknown_notification_is_not_found(client: TestClient) -> None:
    headers = admin_headers(client)

    response = client.post(f"/notifications/{uuid4()}/retry", headers=headers)

    assert response.status_code == 404, response.text


# ── Test notification ───────────────────────────────────────────────────────
def test_send_test_notification_via_provider(client: TestClient) -> None:
    headers = admin_headers(client)

    response = client.post(
        "/notifications/test",
        json={
            "title": "Ping",
            "message": "Hello from the test endpoint",
            "provider": "console",
            "severity": "high",
        },
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["count"] >= 1
    first = body["notifications"][0]
    assert first["subject"] == "[high] Ping"
    assert first["channel"] == "console"
    assert first["status"] == "delivered"


def test_send_test_notification_default_routing(client: TestClient) -> None:
    headers = admin_headers(client)

    response = client.post(
        "/notifications/test",
        json={"title": "Ping", "message": "Default routing"},
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["count"] >= 1


# ── Providers + templates ───────────────────────────────────────────────────
def test_list_providers(client: TestClient) -> None:
    headers = admin_headers(client)

    response = client.get("/notifications/providers", headers=headers)

    assert response.status_code == 200, response.text
    providers = response.json()
    # The console provider is always configured.
    channels = {p["channel"] for p in providers}
    assert "console" in channels
    assert all(p["healthy"] is True for p in providers)


def test_list_templates(client: TestClient) -> None:
    headers = admin_headers(client)

    response = client.get("/notifications/templates", headers=headers)

    assert response.status_code == 200, response.text
    templates = response.json()
    ids = {t["template_id"] for t in templates}
    # The built-in generic templates are always present.
    assert {"default.plain", "default.html", "default.markdown"} <= ids


# ── Not found ───────────────────────────────────────────────────────────────
def test_get_unknown_notification_is_not_found(client: TestClient) -> None:
    headers = admin_headers(client)

    response = client.get(f"/notifications/{uuid4()}", headers=headers)

    assert response.status_code == 404, response.text
    assert response.json()["status_code"] == 404


# ── Validation ──────────────────────────────────────────────────────────────
def test_test_notification_validation_error(client: TestClient) -> None:
    headers = admin_headers(client)

    response = client.post(
        "/notifications/test",
        json={"title": "", "message": "missing title"},
        headers=headers,
    )

    assert response.status_code == 422, response.text


def test_list_rejects_invalid_status_filter(client: TestClient) -> None:
    headers = admin_headers(client)

    response = client.get(
        "/notifications", params={"status": "nonsense"}, headers=headers
    )

    assert response.status_code == 422, response.text


# ── Authentication ──────────────────────────────────────────────────────────
def test_endpoints_require_authentication(client: TestClient) -> None:
    assert client.get("/notifications").status_code == 401
    assert client.get("/notifications/providers").status_code == 401
    assert client.get("/notifications/templates").status_code == 401
    assert client.post("/notifications/test", json={}).status_code == 401


# ── Authorization ───────────────────────────────────────────────────────────
def test_user_without_role_is_forbidden(client: TestClient) -> None:
    # A registered user who belongs to no organization holds no notification role.
    _, headers = register_and_login(client, email="nobody@example.com")

    response = client.get("/notifications", headers=headers)

    assert response.status_code == 403, response.text
    assert response.json()["status_code"] == 403
