"""
processing/cv/geometry.py
-------------------------
Pure, dependency-free 2-D geometry helpers used by the CV event builder.

These deliberately avoid OpenCV/NumPy so the entry/exit/purchase semantics stay
trivially unit-testable and importable without any heavy CV dependency. They
mirror the semantics of the legacy MVP helpers (``utils.side_of_line`` /
``utils.point_in_polygon``) so the real pipeline produces the same events the
original scripts did.
"""

from __future__ import annotations

from collections.abc import Sequence

__all__ = [
    "Point",
    "box_center",
    "box_foot",
    "side_of_line",
    "point_in_polygon",
]

#: A 2-D point in pixel coordinates ``(x, y)``.
Point = tuple[float, float]


def box_center(x: float, y: float, width: float, height: float) -> Point:
    """Return the centre point of a top-left/width-height bounding box."""
    return (x + width / 2.0, y + height / 2.0)


def box_foot(x: float, y: float, width: float, height: float) -> Point:
    """
    Return the bottom-centre ("foot") point of a bounding box.

    The foot point is the standard ground-contact proxy for a standing person
    and is what the indoor/cashier logic tests against a zone polygon.
    """
    return (x + width / 2.0, y + height)


def side_of_line(point: Point, start: Point, end: Point) -> float:
    """
    Signed side of ``point`` relative to the directed line ``start`` → ``end``.

    ``> 0`` on one side, ``< 0`` on the other, ``0`` exactly on the line. The
    sign convention matches ``utils.side_of_line`` so ``entry_direction`` is
    interpreted identically to the legacy entrance counter.
    """
    px, py = point
    x1, y1 = start
    x2, y2 = end
    return (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)


def point_in_polygon(point: Point, polygon: Sequence[Point]) -> bool:
    """
    Return whether ``point`` lies inside ``polygon`` (ray-casting, inclusive).

    A pure-Python even-odd ray-cast so no OpenCV dependency is needed. Points on
    an edge/vertex are treated as inside, matching ``cv2.pointPolygonTest(...)
    >= 0`` used by the legacy indoor pipeline closely enough for zone dwell.
    """
    n = len(polygon)
    if n < 3:
        return False
    px, py = point
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        # Point exactly on a horizontal-crossing edge counts as inside.
        if _on_segment(px, py, xi, yi, xj, yj):
            return True
        intersects = (yi > py) != (yj > py)
        if intersects:
            x_cross = (xj - xi) * (py - yi) / (yj - yi) + xi
            if px < x_cross:
                inside = not inside
        j = i
    return inside


def _on_segment(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> bool:
    """Return whether point ``(px, py)`` lies on the segment ``a``→``b``."""
    cross = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
    if abs(cross) > 1e-9:
        return False
    within_x = min(ax, bx) - 1e-9 <= px <= max(ax, bx) + 1e-9
    within_y = min(ay, by) - 1e-9 <= py <= max(ay, by) + 1e-9
    return within_x and within_y
