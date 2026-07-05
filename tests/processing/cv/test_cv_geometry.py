"""Unit tests for the pure geometry helpers (no OpenCV/NumPy dependency)."""

from __future__ import annotations

from processing.cv.geometry import (
    box_center,
    box_foot,
    point_in_polygon,
    side_of_line,
)


def test_box_center_and_foot() -> None:
    assert box_center(10.0, 20.0, 40.0, 60.0) == (30.0, 50.0)
    assert box_foot(10.0, 20.0, 40.0, 60.0) == (30.0, 80.0)


def test_side_of_line_sign_changes_across_line() -> None:
    start, end = (100.0, 0.0), (100.0, 200.0)
    left = side_of_line((50.0, 100.0), start, end)
    right = side_of_line((150.0, 100.0), start, end)
    on = side_of_line((100.0, 100.0), start, end)
    assert left > 0.0
    assert right < 0.0
    assert on == 0.0


def test_point_in_polygon_inside_and_outside() -> None:
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    assert point_in_polygon((5.0, 5.0), square) is True
    assert point_in_polygon((15.0, 5.0), square) is False


def test_point_in_polygon_on_edge_is_inside() -> None:
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    assert point_in_polygon((0.0, 5.0), square) is True


def test_point_in_polygon_degenerate_polygon_is_outside() -> None:
    assert point_in_polygon((1.0, 1.0), [(0.0, 0.0), (2.0, 2.0)]) is False
