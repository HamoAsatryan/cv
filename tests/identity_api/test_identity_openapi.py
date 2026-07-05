"""OpenAPI documentation tests for the Identity API."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_openapi_lists_every_required_endpoint(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    required = {
        ("/auth/register", "post"),
        ("/auth/login", "post"),
        ("/auth/logout", "post"),
        ("/auth/refresh", "post"),
        ("/users/me", "get"),
        ("/users/me", "patch"),
        ("/organizations", "get"),
        ("/organizations", "post"),
        ("/projects", "get"),
        ("/projects", "post"),
    }
    for path, method in required:
        assert path in paths, f"missing path {path}"
        assert method in paths[path], f"missing {method} on {path}"


def test_openapi_documents_bearer_security(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    schemes = schema["components"]["securitySchemes"]
    assert any(s.get("scheme") == "bearer" for s in schemes.values())


def test_docs_available(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
