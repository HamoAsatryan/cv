"""OpenAPI documentation tests for the Zone API."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_openapi_lists_every_zone_endpoint(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    required = {
        ("/zones", "get"),
        ("/zones", "post"),
        ("/zones/{zone_id}", "get"),
        ("/zones/{zone_id}", "patch"),
        ("/zones/{zone_id}", "delete"),
        ("/zones/{zone_id}/enable", "post"),
        ("/zones/{zone_id}/disable", "post"),
        ("/zones/{zone_id}/clone", "post"),
    }
    for path, method in required:
        assert path in paths, f"missing path {path}"
        assert method in paths[path], f"missing {method} on {path}"


def test_openapi_documents_bearer_security(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    schemes = schema["components"]["securitySchemes"]
    assert any(s.get("scheme") == "bearer" for s in schemes.values())


def test_identity_and_camera_endpoints_are_also_mounted(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert ("/auth/login" in paths) and ("/projects" in paths)
    assert "/cameras" in paths


def test_docs_available(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
