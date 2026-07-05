"""
tests/api/test_health.py
------------------------
Endpoint tests for ``GET /health``, ``GET /live``, and ``GET /ready``.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.config import ApiSettings, API_VERSION, PLATFORM_VERSION
from api.factory import create_app
from composition import RetailIntelligencePlatform


class TestHealthEndpoint:
    def test_health_ok_on_wired_platform(self, client: TestClient) -> None:
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "healthy"
        assert body["platform_running"] is True
        assert body["storage"] == "healthy"
        assert body["analytics"] == "healthy"
        assert body["version"] == API_VERSION
        assert body["api_version"] == API_VERSION
        assert body["platform_version"] == PLATFORM_VERSION
        assert body["uptime_seconds"] >= 0.0

    def test_health_has_process_headers(self, client: TestClient) -> None:
        response = client.get("/health")
        assert "X-Request-ID" in response.headers
        assert "X-Process-Time-Ms" in response.headers

    def test_health_ok_without_dashboard(
        self, minimal_client: TestClient
    ) -> None:
        # Dashboard disabled: health falls back to public liveness probes.
        response = minimal_client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["storage"] == "healthy"
        assert body["analytics"] == "healthy"
        assert body["status"] == "healthy"


class TestLivenessEndpoint:
    def test_live_is_200_and_alive(self, client: TestClient) -> None:
        response = client.get("/live")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "alive"
        assert body["uptime_seconds"] >= 0.0

    def test_live_stays_200_when_platform_down(
        self, platform: RetailIntelligencePlatform, settings: ApiSettings
    ) -> None:
        # Liveness must not depend on subsystem health: a downstream outage
        # must never cause a restart loop.
        app = create_app(settings=settings, platform=platform)
        with TestClient(app) as tc:
            platform.close()
            assert tc.get("/live").status_code == 200


class TestReadinessEndpoint:
    def test_ready_is_200_when_healthy(self, client: TestClient) -> None:
        response = client.get("/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["ready"] is True
        assert body["platform_running"] is True
        assert body["storage"] == "healthy"
        assert body["analytics"] == "healthy"

    def test_ready_is_503_when_platform_stopped(
        self, platform: RetailIntelligencePlatform, settings: ApiSettings
    ) -> None:
        app = create_app(settings=settings, platform=platform)
        with TestClient(app) as tc:
            assert tc.get("/ready").json()["ready"] is True
            platform.close()
            response = tc.get("/ready")
            assert response.status_code == 503
            assert response.json()["ready"] is False


class TestHealthStatusCode:
    def test_health_is_503_when_platform_stopped(
        self, platform: RetailIntelligencePlatform, settings: ApiSettings
    ) -> None:
        app = create_app(settings=settings, platform=platform)
        with TestClient(app) as tc:
            assert tc.get("/health").status_code == 200
            platform.close()
            response = tc.get("/health")
            assert response.status_code == 503
            body = response.json()
            assert body["status"] == "unavailable"
            assert body["platform_running"] is False
