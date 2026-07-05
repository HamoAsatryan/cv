"""
tests/api/test_errors.py
------------------------
Integration tests for the API's error handling: validation (422), disabled
subsystems (503), client-facing sanitisation of server-side faults, and the
uniform JSON error envelope.
"""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from analytics.ports.errors import DataAccessError
from api.config import ApiSettings
from api.factory import create_app
from composition import RetailIntelligencePlatform


class TestValidationErrors:
    def test_inverted_window_is_422(self, client: TestClient) -> None:
        response = client.get(
            "/analytics/conversion",
            params={
                "time_from": "2030-01-01T00:00:00Z",
                "time_to": "2020-01-01T00:00:00Z",
            },
        )
        assert response.status_code == 422
        body = response.json()
        assert body["status_code"] == 422
        assert body["error_type"]
        assert body["detail"]

    def test_bad_datetime_is_422(self, client: TestClient) -> None:
        response = client.get(
            "/analytics/conversion", params={"time_from": "not-a-date"}
        )
        assert response.status_code == 422
        assert response.json()["error_type"] == "RequestValidationError"

    def test_bad_grid_resolution_is_422(self, client: TestClient) -> None:
        response = client.get("/analytics/heatmap", params={"cols": 0})
        assert response.status_code == 422

    def test_unknown_query_param_is_rejected(self, client: TestClient) -> None:
        # WindowParams forbids extra fields.
        response = client.get("/analytics/conversion", params={"bogus": "1"})
        assert response.status_code == 422


class TestServiceUnavailable:
    def test_disabled_dashboard_is_503(
        self, minimal_client: TestClient
    ) -> None:
        response = minimal_client.get("/dashboard")
        assert response.status_code == 503
        body = response.json()
        assert body["error_type"] == "PlatformLifecycleError"
        assert body["status_code"] == 503


class TestNotFound:
    def test_unknown_route_is_404(self, client: TestClient) -> None:
        assert client.get("/does-not-exist").status_code == 404


#: A secret-bearing internal detail a downstream failure might wrap; it must
#: never reach the client, but must be present in the server-side log.
_SECRET = "driver detail: /var/lib/rip/events.db is locked (sqlite code 5)"


class TestErrorSanitisation:
    def _client_with_failing_conversion(
        self, platform: RetailIntelligencePlatform, settings: ApiSettings
    ) -> TestClient:
        def boom(*_args: object, **_kwargs: object) -> object:
            raise DataAccessError(_SECRET)

        # Force the downstream analytics read to fail with a sensitive message.
        platform.analytics.conversion.conversion_rate = boom  # type: ignore[method-assign]
        app = create_app(settings=settings, platform=platform)
        return TestClient(app)

    def test_downstream_failure_is_503_and_sanitised(
        self, platform: RetailIntelligencePlatform, settings: ApiSettings
    ) -> None:
        with self._client_with_failing_conversion(platform, settings) as tc:
            response = tc.get("/analytics/conversion")
        assert response.status_code == 503
        body = response.json()
        # Stable machine-readable category is preserved.
        assert body["error_type"] == "DataAccessError"
        assert body["status_code"] == 503
        # The sensitive internal detail is NOT leaked to the client.
        assert _SECRET not in body["detail"]
        assert "unavailable" in body["detail"].lower()

    def test_downstream_failure_is_fully_logged_server_side(
        self,
        platform: RetailIntelligencePlatform,
        settings: ApiSettings,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        with caplog.at_level(logging.ERROR, logger="api.errors"):
            with self._client_with_failing_conversion(platform, settings) as tc:
                tc.get("/analytics/conversion")
        # Full detail (including the sensitive string) is preserved in the log.
        assert any(_SECRET in record.getMessage() for record in caplog.records)
