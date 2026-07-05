"""
zones/domain.py
---------------
The Zones context's framework-free domain: the :class:`Zone` aggregate, its
geometry value objects (:class:`ZonePoint`, :class:`ZonePolygon`), the tuning
:class:`ZoneSettings`, and the enumerations that describe a zone's purpose
(:class:`ZoneType`), geometric form (:class:`ZoneShape`), and operational state
(:class:`ZoneStatus`).

A zone is a *logical area* drawn on the frame of exactly one camera. The
aggregate is a frozen dataclass whose lifecycle methods return **new** instances
(never mutating in place), mirroring the Cameras/Projects aggregates, so the
domain stays pure, deterministic, and trivially unit-testable — no persistence,
no framework, no I/O.

Future compatibility
--------------------
The geometry is deliberately shaped so a future Processing Pipeline can, without
any redesign, call::

    zone.contains(point)        # is a tracked point inside the zone?
    zone.intersects(other)      # do two zones overlap?
    zone.center()               # the zone's centroid
    zone.area()                 # the zone's area

None of those consumers (Processing, Analytics, …) are implemented here — the
model is simply shaped so they can be, later. The geometry helpers are pure
Python (no OpenCV/NumPy) so they stay importable and testable in isolation.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

__all__ = [
    "ZoneType",
    "ZoneShape",
    "ZoneStatus",
    "ZonePoint",
    "ZonePolygon",
    "ZoneSettings",
    "Zone",
]

#: Absolute tolerance for geometric coordinate comparisons.
_EPS: float = 1e-9


class ZoneType(str, Enum):
    """
    The retail purpose a zone represents.

    The set is intentionally curated but *open for extension*: a future purpose
    is added as a new member here without changing any existing code that
    switches on the value. ``CUSTOM`` is the catch-all for a purpose the
    platform does not (yet) name.
    """

    ENTRY = "entry"
    EXIT = "exit"
    CHECKOUT = "checkout"
    AISLE = "aisle"
    SHELF = "shelf"
    PROMOTION = "promotion"
    QUEUE = "queue"
    CUSTOM = "custom"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class ZoneShape(str, Enum):
    """
    The geometric form of a zone.

    Only :attr:`POLYGON` is supported today; the enum exists so richer forms
    (a rectangle, a line, a circle) can be added later without reshaping the
    aggregate or its persistence.
    """

    POLYGON = "polygon"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


class ZoneStatus(str, Enum):
    """
    A zone's operational (administrative) state.

    * ``ACTIVE`` — enabled; participates in downstream processing/analytics.
    * ``DISABLED`` — administratively disabled; ignored by consumers.
    """

    ACTIVE = "active"
    DISABLED = "disabled"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


@dataclass(frozen=True, slots=True)
class ZonePoint:
    """
    A single 2-D vertex in a zone's coordinate space.

    Coordinates are expressed in the camera frame's own space (pixels, or a
    normalised ``0..1`` space — the domain is agnostic) and must be finite and
    non-negative. The value object is immutable and hashable so polygons compare
    and de-duplicate structurally.

    Attributes:
        x: Horizontal coordinate (finite, ``>= 0``).
        y: Vertical coordinate (finite, ``>= 0``).
    """

    x: float
    y: float

    def __post_init__(self) -> None:
        for name, value in (("x", self.x), ("y", self.y)):
            if not math.isfinite(value):
                raise ValueError(f"zone point {name} must be a finite number")
            if value < 0:
                raise ValueError(f"zone point {name} must not be negative")

    def is_close(self, other: "ZonePoint", *, eps: float = _EPS) -> bool:
        """Return whether ``other`` is within ``eps`` of this point."""
        return abs(self.x - other.x) <= eps and abs(self.y - other.y) <= eps

    def to_dict(self) -> dict[str, float]:
        """Project onto a JSON-serialisable mapping."""
        return {"x": self.x, "y": self.y}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ZonePoint":
        """Rebuild from a mapping produced by :meth:`to_dict`."""
        return cls(x=float(data["x"]), y=float(data["y"]))

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"({self.x}, {self.y})"


def _normalise_points(points: Iterable[ZonePoint]) -> tuple[ZonePoint, ...]:
    """
    Return the validated, open (non-closed) vertex ring for a polygon.

    Accepts an explicitly *closed* ring (whose last vertex repeats the first)
    and drops the redundant closing vertex, so both closed and open inputs
    normalise to the same canonical open ring. Enforces the polygon invariants:

    * non-empty and at least three distinct vertices;
    * no duplicated *consecutive* vertices (the closing repeat aside).

    Raises:
        ValueError: Any invariant is violated.
    """
    ordered = tuple(points)
    if not ordered:
        raise ValueError("a zone polygon must not be empty")

    # Support a closed ring: a trailing vertex equal to the first is the
    # explicit closing point and is dropped to yield the canonical open ring.
    if len(ordered) >= 2 and ordered[0].is_close(ordered[-1]):
        ordered = ordered[:-1]

    if len(ordered) < 3:
        raise ValueError("a zone polygon must have at least 3 points")

    for index in range(len(ordered)):
        current = ordered[index]
        nxt = ordered[(index + 1) % len(ordered)]
        if current.is_close(nxt):
            raise ValueError(
                "a zone polygon must not contain duplicated consecutive points"
            )
    return ordered


@dataclass(frozen=True, slots=True)
class ZonePolygon:
    """
    An ordered, closed polygon describing a zone's boundary.

    The polygon is stored as its canonical *open* ring of :class:`ZonePoint`
    vertices (the closing edge from the last vertex back to the first is
    implicit). Construction validates the geometry, so an invalid polygon can
    never exist in memory. The geometry helpers (:meth:`contains`,
    :meth:`intersects`, :meth:`center`, :meth:`area`) are pure and side-effect
    free, ready for a future Processing Pipeline to consume.

    Attributes:
        points: The ordered vertices (at least three; no consecutive repeats).
    """

    points: tuple[ZonePoint, ...]

    def __init__(self, points: Iterable[ZonePoint]) -> None:
        object.__setattr__(self, "points", _normalise_points(points))

    # ── Introspection ─────────────────────────────────────────────────────
    @property
    def vertex_count(self) -> int:
        """The number of vertices in the canonical open ring."""
        return len(self.points)

    def closed_points(self) -> tuple[ZonePoint, ...]:
        """Return the ring with the first vertex repeated at the end."""
        return (*self.points, self.points[0])

    # ── Geometry (pure; future pipeline surface) ──────────────────────────
    def area(self) -> float:
        """
        Return the polygon's area via the shoelace formula (always ``>= 0``).

        The sign of the signed area depends on winding order; the magnitude is
        returned so callers need not care whether vertices run clockwise or
        counter-clockwise.
        """
        pts = self.points
        total = 0.0
        for index in range(len(pts)):
            a = pts[index]
            b = pts[(index + 1) % len(pts)]
            total += a.x * b.y - b.x * a.y
        return abs(total) / 2.0

    def center(self) -> ZonePoint:
        """
        Return the polygon's centroid.

        Uses the area-weighted polygon centroid when the polygon has non-zero
        area, and falls back to the vertex average for a degenerate (zero-area)
        polygon so a point is always returned.
        """
        pts = self.points
        signed_area = 0.0
        cx = 0.0
        cy = 0.0
        for index in range(len(pts)):
            a = pts[index]
            b = pts[(index + 1) % len(pts)]
            cross = a.x * b.y - b.x * a.y
            signed_area += cross
            cx += (a.x + b.x) * cross
            cy += (a.y + b.y) * cross
        signed_area /= 2.0
        if abs(signed_area) <= _EPS:
            avg_x = sum(p.x for p in pts) / len(pts)
            avg_y = sum(p.y for p in pts) / len(pts)
            return ZonePoint(x=avg_x, y=avg_y)
        factor = 1.0 / (6.0 * signed_area)
        return ZonePoint(x=cx * factor, y=cy * factor)

    def contains(self, point: ZonePoint) -> bool:
        """
        Return whether ``point`` lies inside the polygon (boundary inclusive).

        A pure-Python even-odd ray-cast; a point exactly on an edge or vertex is
        treated as inside. This mirrors the semantics a downstream dwell/zone
        analytic expects (``cv2.pointPolygonTest(...) >= 0``).
        """
        pts = self.points
        n = len(pts)
        inside = False
        j = n - 1
        for i in range(n):
            pi = pts[i]
            pj = pts[j]
            if _on_segment(point, pi, pj):
                return True
            intersects = (pi.y > point.y) != (pj.y > point.y)
            if intersects:
                x_cross = (pj.x - pi.x) * (point.y - pi.y) / (pj.y - pi.y) + pi.x
                if point.x < x_cross:
                    inside = not inside
            j = i
        return inside

    def intersects(self, other: "ZonePolygon") -> bool:
        """
        Return whether this polygon overlaps ``other``.

        Two polygons overlap when any of their edges cross, or when either
        polygon fully contains a vertex of the other (the containment case
        catches one polygon nested inside the other with no edge crossings).
        """
        for a1, a2 in _edges(self.points):
            for b1, b2 in _edges(other.points):
                if _segments_intersect(a1, a2, b1, b2):
                    return True
        if any(self.contains(p) for p in other.points):
            return True
        if any(other.contains(p) for p in self.points):
            return True
        return False

    # ── Serialisation ─────────────────────────────────────────────────────
    def to_list(self) -> list[dict[str, float]]:
        """Project onto a JSON-serialisable list of ``{"x", "y"}`` mappings."""
        return [p.to_dict() for p in self.points]

    @classmethod
    def from_list(cls, data: Sequence[dict[str, Any]]) -> "ZonePolygon":
        """Rebuild from a list produced by :meth:`to_list`."""
        return cls(ZonePoint.from_dict(item) for item in data)


def _edges(
    points: Sequence[ZonePoint],
) -> list[tuple[ZonePoint, ZonePoint]]:
    """Return the closed ring of edges ``(vertex_i, vertex_{i+1})``."""
    return [
        (points[i], points[(i + 1) % len(points)]) for i in range(len(points))
    ]


def _orientation(a: ZonePoint, b: ZonePoint, c: ZonePoint) -> float:
    """Signed area sign of triangle ``a, b, c`` (``>0`` ccw, ``<0`` cw)."""
    return (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)


def _on_segment(point: ZonePoint, a: ZonePoint, b: ZonePoint) -> bool:
    """Return whether ``point`` lies on the segment ``a``→``b``."""
    if abs(_orientation(a, b, point)) > _EPS:
        return False
    within_x = min(a.x, b.x) - _EPS <= point.x <= max(a.x, b.x) + _EPS
    within_y = min(a.y, b.y) - _EPS <= point.y <= max(a.y, b.y) + _EPS
    return within_x and within_y


def _segments_intersect(
    a1: ZonePoint, a2: ZonePoint, b1: ZonePoint, b2: ZonePoint
) -> bool:
    """Return whether segment ``a1a2`` intersects segment ``b1b2``."""
    d1 = _orientation(b1, b2, a1)
    d2 = _orientation(b1, b2, a2)
    d3 = _orientation(a1, a2, b1)
    d4 = _orientation(a1, a2, b2)
    if ((d1 > _EPS) != (d2 > _EPS)) and ((d3 > _EPS) != (d4 > _EPS)):
        return True
    # Collinear/touching cases.
    if _on_segment(a1, b1, b2) or _on_segment(a2, b1, b2):
        return True
    if _on_segment(b1, a1, a2) or _on_segment(b2, a1, a2):
        return True
    return False


@dataclass(frozen=True, slots=True)
class ZoneSettings:
    """
    The tuning parameters of a zone (everything but its geometry/identity).

    Attributes:
        color: An optional display colour hint (e.g. ``"#FF8800"``) a future
            editor/overlay can use; the backend treats it as opaque.
        priority: An ordering hint when zones overlap (higher wins); consumed by
            a future pipeline, modelled now so zones can be configured up front.
        metadata: A free-form, JSON-serialisable bag for deployment-specific
            annotations.
    """

    color: str | None = None
    priority: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.priority < 0:
            raise ValueError("zone priority must not be negative")

    def to_dict(self) -> dict[str, Any]:
        """Project the whole settings document onto a JSON-serialisable mapping."""
        return {
            "color": self.color,
            "priority": self.priority,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ZoneSettings":
        """Rebuild a settings document from a mapping produced by :meth:`to_dict`."""
        color = data.get("color")
        return cls(
            color=str(color) if color is not None else None,
            priority=int(data.get("priority", 0)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True, slots=True)
class Zone:
    """
    The zone aggregate: a logical area drawn on one camera's frame.

    Lifecycle methods return copies rather than mutating, so a zone is a value
    with a small state machine::

        ACTIVE ──disable──▶ DISABLED
           ▲                   │
           └──── enable ───────┘

    Attributes:
        zone_id: Stable unique identity (UUID).
        camera_id: The owning camera's id (a zone belongs to exactly one).
        name: Human-readable display name, unique within the camera.
        type: The :class:`ZoneType` describing the zone's retail purpose.
        polygon: The :class:`ZonePolygon` boundary.
        shape: The :class:`ZoneShape` (currently always ``POLYGON``).
        status: The current :class:`ZoneStatus`.
        settings: The tuning :class:`ZoneSettings`.
        created_at: UTC creation timestamp.
        updated_at: UTC timestamp of the last mutation.
    """

    zone_id: UUID
    camera_id: UUID
    name: str
    type: ZoneType
    polygon: ZonePolygon
    shape: ZoneShape = ZoneShape.POLYGON
    status: ZoneStatus = ZoneStatus.ACTIVE
    settings: ZoneSettings = field(default_factory=ZoneSettings)
    created_at: datetime = field(default_factory=lambda: datetime.min)
    updated_at: datetime = field(default_factory=lambda: datetime.min)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("zone name must not be empty")
        if self.shape is not ZoneShape.POLYGON:
            raise ValueError("only polygon zones are supported")

    # ── Derived, pipeline-facing identity ─────────────────────────────────
    @property
    def zone_ref(self) -> str:
        """
        A stable reference key for pipeline/analytics correlation.

        Modelled now so a future Processing Pipeline can attribute in-zone
        events back to this zone without a schema change.
        """
        return f"zone:{self.zone_id}"

    @property
    def is_enabled(self) -> bool:
        """Whether the zone is administratively enabled (``ACTIVE``)."""
        return self.status is ZoneStatus.ACTIVE

    # ── Geometry delegation (future pipeline surface) ─────────────────────
    def contains(self, point: ZonePoint) -> bool:
        """Return whether ``point`` lies inside the zone (boundary inclusive)."""
        return self.polygon.contains(point)

    def intersects(self, other: "Zone") -> bool:
        """Return whether this zone's polygon overlaps ``other``'s polygon."""
        return self.polygon.intersects(other.polygon)

    def center(self) -> ZonePoint:
        """Return the zone's centroid."""
        return self.polygon.center()

    def area(self) -> float:
        """Return the zone's area."""
        return self.polygon.area()

    # ── Configuration mutations ───────────────────────────────────────────
    def rename(self, name: str, *, now: datetime) -> "Zone":
        """Return a copy with a new display ``name``."""
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("zone name must not be empty")
        return replace(self, name=cleaned, updated_at=now)

    def with_type(self, type: ZoneType, *, now: datetime) -> "Zone":
        """Return a copy with a new :class:`ZoneType`."""
        return replace(self, type=type, updated_at=now)

    def with_polygon(self, polygon: ZonePolygon, *, now: datetime) -> "Zone":
        """Return a copy whose boundary polygon is replaced."""
        return replace(self, polygon=polygon, updated_at=now)

    def with_settings(self, settings: ZoneSettings, *, now: datetime) -> "Zone":
        """Return a copy whose tuning settings are replaced."""
        return replace(self, settings=settings, updated_at=now)

    # ── Lifecycle transitions ─────────────────────────────────────────────
    def enable(self, *, now: datetime) -> "Zone":
        """Return an enabled copy (``DISABLED`` → ``ACTIVE``; else unchanged)."""
        if self.status is ZoneStatus.ACTIVE:
            return self
        return replace(self, status=ZoneStatus.ACTIVE, updated_at=now)

    def disable(self, *, now: datetime) -> "Zone":
        """Return a disabled copy (``ACTIVE`` → ``DISABLED``; else unchanged)."""
        if self.status is ZoneStatus.DISABLED:
            return self
        return replace(self, status=ZoneStatus.DISABLED, updated_at=now)
