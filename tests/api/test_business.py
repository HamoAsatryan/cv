"""
tests/api/test_business.py
--------------------------
Endpoint tests for ``GET /business/evaluation``.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


class TestBusinessEvaluation:
    def test_evaluation_shape(self, fed_client: TestClient) -> None:
        response = fed_client.get("/business/evaluation")
        assert response.status_code == 200
        body = response.json()
        assert "results" in body
        assert isinstance(body["results"], list)
        assert isinstance(body["executed_rule_ids"], list)
        assert "is_triggered" in body
        assert "evaluated_at" in body

    def test_evaluation_triggers_on_congestion(
        self, fed_client: TestClient
    ) -> None:
        response = fed_client.get("/business/evaluation")
        body = response.json()
        # 10 visitors funnelled through the cashier with few purchases should
        # trigger at least one rule.
        assert body["is_triggered"] is True
        for result in body["results"]:
            assert result["severity"] in {
                "info",
                "low",
                "medium",
                "high",
                "critical",
            }

    def test_rule_id_filter(self, fed_client: TestClient) -> None:
        full = fed_client.get("/business/evaluation").json()
        if not full["executed_rule_ids"]:
            return
        target = full["executed_rule_ids"][0]
        filtered = fed_client.get(
            "/business/evaluation", params={"rule_id": target}
        ).json()
        assert filtered["executed_rule_ids"] == [target]

    def test_business_disabled_returns_503(
        self, minimal_client: TestClient
    ) -> None:
        response = minimal_client.get("/business/evaluation")
        assert response.status_code == 503
        assert response.json()["error_type"] == "PlatformLifecycleError"
