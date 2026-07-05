"""
tests/api/test_recommendations.py
---------------------------------
Endpoint tests for ``GET /recommendations`` and
``GET /recommendations/high-priority``.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

_SEVERITY_LEVEL = {
    "info": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


class TestRecommendations:
    def test_report_shape(self, fed_client: TestClient) -> None:
        response = fed_client.get("/recommendations")
        assert response.status_code == 200
        body = response.json()
        assert "recommendations" in body
        assert isinstance(body["recommendations"], list)
        assert "generated_at" in body
        for rec in body["recommendations"]:
            assert rec["recommendation_id"]
            assert 0.0 <= rec["confidence"] <= 1.0
            assert isinstance(rec["supporting_rule_ids"], list)

    def test_high_priority_subset(self, fed_client: TestClient) -> None:
        response = fed_client.get("/recommendations/high-priority")
        assert response.status_code == 200
        body = response.json()
        # Every returned recommendation is at least HIGH severity.
        for rec in body["recommendations"]:
            assert _SEVERITY_LEVEL[rec["severity"]] >= _SEVERITY_LEVEL["high"]

    def test_high_priority_is_priority_ordered(
        self, fed_client: TestClient
    ) -> None:
        response = fed_client.get(
            "/recommendations/high-priority", params={"min_severity": "info"}
        )
        assert response.status_code == 200
        recs = response.json()["recommendations"]
        priorities = [r["priority"] for r in recs]
        assert priorities == sorted(priorities, reverse=True)

    def test_min_severity_info_returns_all(self, fed_client: TestClient) -> None:
        full = fed_client.get("/recommendations").json()
        info = fed_client.get(
            "/recommendations/high-priority", params={"min_severity": "info"}
        ).json()
        assert len(info["recommendations"]) == len(full["recommendations"])

    def test_recommendations_disabled_returns_503(
        self, minimal_client: TestClient
    ) -> None:
        response = minimal_client.get("/recommendations")
        assert response.status_code == 503
        assert response.json()["error_type"] == "PlatformLifecycleError"
