"""
tests/api/test_system.py
------------------------
Endpoint tests for ``GET /system/info`` and ``GET /system/status``.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.config import API_VERSION, PLATFORM_VERSION


class TestSystemInfo:
    def test_info_reports_versions_and_subsystems(
        self, client: TestClient
    ) -> None:
        response = client.get("/system/info")
        assert response.status_code == 200
        body = response.json()
        assert body["api_version"] == API_VERSION
        assert body["platform_version"] == PLATFORM_VERSION
        assert body["name"]
        subsystems = body["subsystems"]
        assert subsystems["storage"] is True
        assert subsystems["analytics"] is True
        assert subsystems["dashboard"] is True
        assert subsystems["business"] is True
        assert subsystems["recommendation"] is True
        assert subsystems["realtime"] is True

    def test_info_reflects_disabled_subsystems(
        self, minimal_client: TestClient
    ) -> None:
        response = minimal_client.get("/system/info")
        assert response.status_code == 200
        subsystems = response.json()["subsystems"]
        assert subsystems["storage"] is True
        assert subsystems["analytics"] is True
        assert subsystems["dashboard"] is False
        assert subsystems["business"] is False
        assert subsystems["recommendation"] is False


class TestSystemStatus:
    def test_status_reports_running(self, client: TestClient) -> None:
        response = client.get("/system/status")
        assert response.status_code == 200
        body = response.json()
        assert body["platform_running"] is True
        assert body["uptime_seconds"] >= 0.0
        assert "subsystems" in body
