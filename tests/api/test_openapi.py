"""
tests/api/test_openapi.py
-------------------------
Tests for the generated OpenAPI document and the interactive docs.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.config import API_VERSION

EXPECTED_PATHS = {
    "/health",
    "/dashboard",
    "/analytics/conversion",
    "/analytics/dwell",
    "/analytics/heatmap",
    "/analytics/zones",
    "/analytics/realtime",
    "/business/evaluation",
    "/recommendations",
    "/recommendations/high-priority",
    "/system/info",
    "/system/status",
}


class TestOpenApi:
    def test_openapi_is_served(self, client: TestClient) -> None:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        schema = response.json()
        assert schema["openapi"].startswith("3.")
        assert schema["info"]["version"] == API_VERSION
        assert schema["info"]["title"]

    def test_all_endpoints_documented(self, client: TestClient) -> None:
        schema = client.get("/openapi.json").json()
        assert EXPECTED_PATHS.issubset(set(schema["paths"]))

    def test_every_documented_path_is_a_get(self, client: TestClient) -> None:
        paths = client.get("/openapi.json").json()["paths"]
        for path in EXPECTED_PATHS:
            assert "get" in paths[path]

    def test_response_models_present_in_components(
        self, client: TestClient
    ) -> None:
        schema = client.get("/openapi.json").json()
        components = schema["components"]["schemas"]
        for name in (
            "HealthSchema",
            "DashboardSnapshotSchema",
            "ConversionReportSchema",
            "RuleEvaluationSchema",
            "RecommendationReportSchema",
            "SystemInfoSchema",
        ):
            assert name in components

    def test_tags_documented(self, client: TestClient) -> None:
        schema = client.get("/openapi.json").json()
        tag_names = {t["name"] for t in schema.get("tags", [])}
        assert {
            "health",
            "dashboard",
            "analytics",
            "business",
            "recommendations",
            "system",
        }.issubset(tag_names)

    def test_docs_available(self, client: TestClient) -> None:
        assert client.get("/docs").status_code == 200
        assert client.get("/redoc").status_code == 200
