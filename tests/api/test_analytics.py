"""
tests/api/test_analytics.py
---------------------------
Endpoint tests for the analytics endpoints (conversion, dwell, heatmap, zones,
realtime).
"""

from __future__ import annotations

from fastapi.testclient import TestClient


class TestConversion:
    def test_conversion_report(self, fed_client: TestClient) -> None:
        response = fed_client.get("/analytics/conversion")
        assert response.status_code == 200
        body = response.json()
        assert body["visitors"] == 10
        assert body["purchases"] == 3
        assert body["conversion_rate"] == 0.3
        assert body["conversion_percentage"] == 30.0

    def test_conversion_empty_is_safe(self, client: TestClient) -> None:
        response = client.get("/analytics/conversion")
        assert response.status_code == 200
        body = response.json()
        assert body["visitors"] == 0
        assert body["conversion_rate"] == 0.0


class TestDwell:
    def test_dwell_report(self, fed_client: TestClient) -> None:
        response = fed_client.get("/analytics/dwell")
        assert response.status_code == 200
        body = response.json()
        assert body["sample_count"] == 3
        assert body["average_seconds"] == 6.0
        assert any(s["source"] == "indoor_camera" for s in body["per_source"])
        assert body["percentiles"]

    def test_dwell_custom_percentiles(self, fed_client: TestClient) -> None:
        response = fed_client.get(
            "/analytics/dwell", params={"percentile": ["50", "99"]}
        )
        assert response.status_code == 200
        pcts = {p["percentile"] for p in response.json()["percentiles"]}
        assert pcts == {50.0, 99.0}


class TestHeatmap:
    def test_heatmap_report(self, fed_client: TestClient) -> None:
        response = fed_client.get("/analytics/heatmap")
        assert response.status_code == 200
        body = response.json()
        assert body["positioned_events"] > 0
        assert len(body["cells"]) == body["grid"]["rows"]
        assert len(body["cells"][0]) == body["grid"]["cols"]

    def test_heatmap_custom_grid(self, fed_client: TestClient) -> None:
        response = fed_client.get(
            "/analytics/heatmap",
            params={
                "min_x": 0,
                "min_y": 0,
                "max_x": 640,
                "max_y": 480,
                "cols": 4,
                "rows": 3,
            },
        )
        assert response.status_code == 200
        grid = response.json()["grid"]
        assert grid["cols"] == 4
        assert grid["rows"] == 3


class TestZones:
    def test_zone_report(self, fed_client: TestClient) -> None:
        response = fed_client.get("/analytics/zones")
        assert response.status_code == 200
        body = response.json()
        assert "cashier" in body["zone_names"]
        assert body["zoned_events"] > 0
        assert body["busiest_zone"] == "cashier"


class TestRealtime:
    def test_realtime_snapshot(self, fed_client: TestClient) -> None:
        response = fed_client.get("/analytics/realtime")
        assert response.status_code == 200
        body = response.json()
        assert body["processed_events"] == 13
        assert body["visitor_count"] == 10
        assert body["purchase_count"] == 3

    def test_realtime_disabled_returns_503(
        self, minimal_client: TestClient
    ) -> None:
        response = minimal_client.get("/analytics/realtime")
        assert response.status_code == 503
        assert response.json()["error_type"] == "PlatformLifecycleError"
