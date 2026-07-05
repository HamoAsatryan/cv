"""Unit tests for the framework-free zone geometry (points + polygons)."""

from __future__ import annotations

import math

import pytest

from zones.domain import ZonePoint, ZonePolygon


def _square(size: float = 10.0) -> ZonePolygon:
    return ZonePolygon(
        [
            ZonePoint(0.0, 0.0),
            ZonePoint(size, 0.0),
            ZonePoint(size, size),
            ZonePoint(0.0, size),
        ]
    )


# ── ZonePoint validation ────────────────────────────────────────────────────
def test_point_rejects_negative_coordinates() -> None:
    with pytest.raises(ValueError):
        ZonePoint(-1.0, 0.0)
    with pytest.raises(ValueError):
        ZonePoint(0.0, -5.0)


def test_point_rejects_non_finite_coordinates() -> None:
    with pytest.raises(ValueError):
        ZonePoint(math.nan, 0.0)
    with pytest.raises(ValueError):
        ZonePoint(math.inf, 0.0)


def test_point_round_trips_through_dict() -> None:
    point = ZonePoint(3.5, 7.25)
    assert ZonePoint.from_dict(point.to_dict()) == point


# ── ZonePolygon validation ──────────────────────────────────────────────────
def test_polygon_rejects_empty() -> None:
    with pytest.raises(ValueError):
        ZonePolygon([])


def test_polygon_requires_at_least_three_points() -> None:
    with pytest.raises(ValueError):
        ZonePolygon([ZonePoint(0, 0), ZonePoint(1, 1)])


def test_polygon_rejects_duplicated_consecutive_points() -> None:
    with pytest.raises(ValueError):
        ZonePolygon(
            [
                ZonePoint(0, 0),
                ZonePoint(0, 0),
                ZonePoint(10, 0),
                ZonePoint(10, 10),
            ]
        )


def test_polygon_accepts_and_normalises_closed_ring() -> None:
    # An explicitly closed ring (last == first) is accepted and the redundant
    # closing vertex is dropped from the canonical open ring.
    polygon = ZonePolygon(
        [
            ZonePoint(0, 0),
            ZonePoint(10, 0),
            ZonePoint(10, 10),
            ZonePoint(0, 0),
        ]
    )
    assert polygon.vertex_count == 3


def test_polygon_round_trips_through_list() -> None:
    polygon = _square()
    assert ZonePolygon.from_list(polygon.to_list()).points == polygon.points


# ── Geometry: area / center / contains / intersects ─────────────────────────
def test_area_of_square() -> None:
    assert _square(10.0).area() == pytest.approx(100.0)


def test_area_is_orientation_independent() -> None:
    clockwise = ZonePolygon(
        [
            ZonePoint(0, 0),
            ZonePoint(0, 10),
            ZonePoint(10, 10),
            ZonePoint(10, 0),
        ]
    )
    assert clockwise.area() == pytest.approx(100.0)


def test_center_of_square_is_the_middle() -> None:
    center = _square(10.0).center()
    assert center.x == pytest.approx(5.0)
    assert center.y == pytest.approx(5.0)


def test_contains_interior_and_exterior_points() -> None:
    square = _square(10.0)
    assert square.contains(ZonePoint(5, 5)) is True
    assert square.contains(ZonePoint(50, 50)) is False


def test_contains_is_boundary_inclusive() -> None:
    square = _square(10.0)
    assert square.contains(ZonePoint(0, 5)) is True  # on an edge
    assert square.contains(ZonePoint(0, 0)) is True  # on a vertex


def test_intersects_overlapping_polygons() -> None:
    a = _square(10.0)
    b = ZonePolygon(
        [
            ZonePoint(5, 5),
            ZonePoint(15, 5),
            ZonePoint(15, 15),
            ZonePoint(5, 15),
        ]
    )
    assert a.intersects(b) is True
    assert b.intersects(a) is True


def test_intersects_is_false_for_disjoint_polygons() -> None:
    a = _square(10.0)
    b = ZonePolygon(
        [
            ZonePoint(100, 100),
            ZonePoint(110, 100),
            ZonePoint(110, 110),
            ZonePoint(100, 110),
        ]
    )
    assert a.intersects(b) is False


def test_intersects_detects_full_containment() -> None:
    outer = _square(100.0)
    inner = ZonePolygon(
        [
            ZonePoint(40, 40),
            ZonePoint(60, 40),
            ZonePoint(60, 60),
            ZonePoint(40, 60),
        ]
    )
    # Nested with no edge crossings still counts as intersecting.
    assert outer.intersects(inner) is True
    assert inner.intersects(outer) is True
