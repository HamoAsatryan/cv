"""Tests for the pure geometry helpers in utils.py."""

from __future__ import annotations

import math

import pytest

from utils import get_center, point_in_polygon, side_of_line


def _sign(value: float) -> int:
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


# ──────────────────────────────────────────────────────────────
# side_of_line
# ──────────────────────────────────────────────────────────────
# Line goes from (0, 0) to (0, 10) (pointing "up" the y axis). For this
# orientation a point with x < 0 yields a positive value and x > 0 negative.
@pytest.mark.parametrize(
    "point, expected_sign, label",
    [
        ((-5, 5), 1, "left of the line"),
        ((5, 5), -1, "right of the line"),
        ((0, 5), 0, "exactly on the line"),
        ((0, 0), 0, "on the start endpoint"),
        ((0, 10), 0, "on the end endpoint"),
    ],
)
def test_side_of_line_vertical(point, expected_sign, label):
    result = side_of_line(point, (0, 0), (0, 10))
    assert _sign(result) == expected_sign, label


# For a left-to-right line (0,0)->(10,0) the value reduces to 10*y, so the
# sign simply follows the y coordinate of the point.
@pytest.mark.parametrize(
    "point, expected_sign",
    [
        ((5, -5), -1),  # below the horizontal line
        ((5, 5), 1),    # above it
        ((5, 0), 0),    # on it
    ],
)
def test_side_of_line_horizontal(point, expected_sign):
    result = side_of_line(point, (0, 0), (10, 0))
    assert _sign(result) == expected_sign


def test_side_of_line_is_antisymmetric():
    """Reversing the line direction flips the sign of the result."""
    point = (3, 7)
    forward = side_of_line(point, (0, 0), (10, 10))
    backward = side_of_line(point, (10, 10), (0, 0))
    assert forward == -backward


# ──────────────────────────────────────────────────────────────
# point_in_polygon
# ──────────────────────────────────────────────────────────────
SQUARE = [(0, 0), (10, 0), (10, 10), (0, 10)]
TRIANGLE = [(0, 0), (10, 0), (5, 10)]
# A non-convex "L"-ish shape to exercise the ray-casting more thoroughly.
L_SHAPE = [(0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10)]


@pytest.mark.parametrize(
    "polygon, point, expected, label",
    [
        # Square
        (SQUARE, (5, 5), True, "square: interior point"),
        (SQUARE, (20, 20), False, "square: far outside"),
        (SQUARE, (-1, 5), False, "square: just outside left edge"),
        (SQUARE, (0, 5), True, "square: on left edge (boundary counts as inside)"),
        (SQUARE, (0, 0), True, "square: on a vertex"),
        # Triangle
        (TRIANGLE, (5, 3), True, "triangle: interior point"),
        (TRIANGLE, (0, 9), False, "triangle: outside near apex"),
        (TRIANGLE, (5, 0), True, "triangle: on the base edge"),
        # Concave polygon
        (L_SHAPE, (2, 2), True, "L-shape: inside the body"),
        (L_SHAPE, (7, 7), False, "L-shape: inside the bounding box but in the notch"),
        (L_SHAPE, (1, 8), True, "L-shape: inside the tall arm"),
    ],
)
def test_point_in_polygon(polygon, point, expected, label):
    assert point_in_polygon(point, polygon) is expected, label


# ──────────────────────────────────────────────────────────────
# get_center (small helper used to feed geometry checks)
# ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "box, expected",
    [
        ((0, 0, 10, 10), (5, 5)),
        ((10, 20, 30, 40), (20, 30)),
        ((0, 0, 3, 3), (1, 1)),  # integer truncation of 1.5 -> 1
    ],
)
def test_get_center(box, expected):
    assert get_center(box) == expected
