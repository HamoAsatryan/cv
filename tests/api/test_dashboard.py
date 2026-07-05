"""
tests/api/test_dashboard.py
---------------------------
Endpoint tests for ``GET /dashboard`` (window, source, and section filtering).
"""

from __future__ import annotations

from fastapi.testclient import TestClient


class TestDashboardEndpoint:
    def test_full_snapshot(self, fed_client: TestClient) -> None:
        response = fed_client.get("/dashboard")
        assert response.status_code == 200
        body = response.json()
        assert body["conversion"] is not None
        assert body["conversion"]["visitors"] == 10
        assert body["conversion"]["purchases"] == 3
        assert body["system_status"] in {"operational", "degraded", "unavailable"}
        assert "conversion" in body["available_sections"]

    def test_section_filtering(self, fed_client: TestClient) -> None:
        response = fed_client.get("/dashboard", params={"section": "conversion"})
        assert response.status_code == 200
        body = response.json()
        assert body["conversion"] is not None
        # Non-requested sections are absent from the partial view.
        assert body["heatmap"] is None
        assert body["dwell_time"] is None
        assert body["zones"] is None
        assert body["available_sections"] == ["conversion"]

    def test_source_filtering(self, fed_client: TestClient) -> None:
        response = fed_client.get(
            "/dashboard", params={"source": "entrance_camera"}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["window"]["sources"] == ["entrance_camera"]
        # Only entrance events (the 10 entries) are visitors here.
        assert body["conversion"]["visitors"] == 10
        assert body["conversion"]["purchases"] == 0

    def test_historical_window(self, fed_client: TestClient) -> None:
        response = fed_client.get(
            "/dashboard",
            params={
                "time_from": "2000-01-01T00:00:00Z",
                "time_to": "2000-01-02T00:00:00Z",
            },
        )
        assert response.status_code == 200
        body = response.json()
        # A window entirely in the past sees none of the just-published events.
        assert body["conversion"]["visitors"] == 0
