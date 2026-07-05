"""
tests/api/test_params.py
------------------------
Unit tests for the request models (query-parameter → domain translation).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from analytics import DEFAULT_PERCENTILES  # noqa: F401  (import sanity)
from api.models.params import HeatmapParams, WindowParams
from dashboard import DEFAULT_HEATMAP_GRID


class TestWindowParams:
    def test_naive_datetime_becomes_utc(self) -> None:
        params = WindowParams(time_from=datetime(2026, 1, 1))  # naive
        window = params.to_window()
        assert window.time_from is not None
        assert window.time_from.tzinfo is timezone.utc

    def test_aware_datetime_unchanged(self) -> None:
        aware = datetime(2026, 1, 1, tzinfo=timezone.utc)
        window = WindowParams(time_to=aware).to_window()
        assert window.time_to == aware

    def test_sources_become_tuple(self) -> None:
        window = WindowParams(source=["a", "b"]).to_window()
        assert window.sources == ("a", "b")

    def test_inverted_window_raises(self) -> None:
        params = WindowParams(
            time_from=datetime(2030, 1, 1, tzinfo=timezone.utc),
            time_to=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
        with pytest.raises(ValueError):
            params.to_window()


class TestHeatmapParams:
    def test_defaults_from_grid(self) -> None:
        grid = HeatmapParams().to_grid(DEFAULT_HEATMAP_GRID)
        assert grid == DEFAULT_HEATMAP_GRID

    def test_partial_override(self) -> None:
        grid = HeatmapParams(cols=8, rows=6).to_grid(DEFAULT_HEATMAP_GRID)
        assert grid.cols == 8
        assert grid.rows == 6
        assert grid.max_x == DEFAULT_HEATMAP_GRID.max_x

    def test_invalid_bounds_raise(self) -> None:
        with pytest.raises(ValueError):
            HeatmapParams(min_x=100, max_x=10).to_grid(DEFAULT_HEATMAP_GRID)
