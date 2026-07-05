"""OpenAPI documentation tests for the Camera API."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_openapi_lists_every_camera_endpoint(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    required = {
        ("/cameras", "get"),
        ("/cameras", "post"),
        ("/cameras/{camera_id}", "get"),
        ("/cameras/{camera_id}", "patch"),
        ("/cameras/{camera_id}", "delete"),
        ("/cameras/{camera_id}/start", "post"),
        ("/cameras/{camera_id}/stop", "post"),
        ("/cameras/{camera_id}/restart", "post"),
        ("/cameras/{camera_id}/health", "get"),
    }
    for path, method in required:
        assert path in paths, f"missing path {path}"
        assert method in paths[path], f"missing {method} on {path}"


def test_openapi_documents_bearer_security(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    schemes = schema["components"]["securitySchemes"]
    assert any(s.get("scheme") == "bearer" for s in schemes.values())


def test_identity_endpoints_are_also_mounted(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert ("/auth/login" in paths) and ("/projects" in paths)


def test_docs_available(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
