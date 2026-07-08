"""OpenAPI documentation tests for the Notification API."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_openapi_lists_every_notification_endpoint(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    required = {
        ("/notifications", "get"),
        ("/notifications/{notification_id}", "get"),
        ("/notifications/{notification_id}/attempts", "get"),
        ("/notifications/{notification_id}/retry", "post"),
        ("/notifications/test", "post"),
        ("/notifications/templates", "get"),
        ("/notifications/providers", "get"),
    }
    for path, method in required:
        assert path in paths, f"missing path {path}"
        assert method in paths[path], f"missing {method} on {path}"


def test_openapi_documents_bearer_security(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    schemes = schema["components"]["securitySchemes"]
    assert any(s.get("scheme") == "bearer" for s in schemes.values())


def test_openapi_documents_response_models(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    components = schema["components"]["schemas"]
    assert "NotificationResponse" in components
    assert "NotificationListResponse" in components
    assert "TestNotificationRequest" in components


def test_identity_endpoints_are_also_mounted(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert ("/auth/login" in paths) and ("/projects" in paths)


def test_docs_and_redoc_available(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
