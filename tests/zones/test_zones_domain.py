"""Unit tests for the framework-free zone domain (aggregate + value objects)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from zones.domain import (
    Zone,
    ZonePoint,
    ZonePolygon,
    ZoneSettings,
    ZoneShape,
    ZoneStatus,
    ZoneType,
)

_NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
_LATER = datetime(2026, 1, 2, tzinfo=timezone.utc)


def _polygon() -> ZonePolygon:
    return ZonePolygon(
        [
            ZonePoint(0, 0),
            ZonePoint(10, 0),
            ZonePoint(10, 10),
            ZonePoint(0, 10),
        ]
    )


def _zone(**overrides: object) -> Zone:
    base: dict[str, object] = {
        "zone_id": uuid4(),
        "camera_id": uuid4(),
        "name": "Checkout A",
        "type": ZoneType.CHECKOUT,
        "polygon": _polygon(),
        "created_at": _NOW,
        "updated_at": _NOW,
    }
    base.update(overrides)
    return Zone(**base)  # type: ignore[arg-type]


# ── Settings ────────────────────────────────────────────────────────────────
def test_settings_round_trip_through_dict() -> None:
    settings = ZoneSettings(color="#FF8800", priority=5, metadata={"floor": "1"})
    assert ZoneSettings.from_dict(settings.to_dict()) == settings


def test_settings_rejects_negative_priority() -> None:
    with pytest.raises(ValueError):
        ZoneSettings(priority=-1)


# ── Aggregate validation ────────────────────────────────────────────────────
def test_zone_rejects_blank_name() -> None:
    with pytest.raises(ValueError):
        _zone(name="   ")


def test_zone_defaults_to_active_polygon_shape() -> None:
    zone = _zone()
    assert zone.status is ZoneStatus.ACTIVE
    assert zone.shape is ZoneShape.POLYGON
    assert zone.is_enabled is True


# ── Derived identity ────────────────────────────────────────────────────────
def test_zone_ref_is_stable_pipeline_key() -> None:
    zone = _zone()
    assert zone.zone_ref == f"zone:{zone.zone_id}"


# ── Geometry delegation ─────────────────────────────────────────────────────
def test_zone_delegates_geometry_to_polygon() -> None:
    zone = _zone()
    assert zone.contains(ZonePoint(5, 5)) is True
    assert zone.area() == pytest.approx(100.0)
    assert zone.center().x == pytest.approx(5.0)


def test_zone_intersects_other_zone() -> None:
    a = _zone()
    b = _zone(
        polygon=ZonePolygon(
            [
                ZonePoint(5, 5),
                ZonePoint(15, 5),
                ZonePoint(15, 15),
                ZonePoint(5, 15),
            ]
        )
    )
    assert a.intersects(b) is True


# ── Lifecycle / mutations (return copies) ───────────────────────────────────
def test_rename_returns_updated_copy() -> None:
    zone = _zone()
    renamed = zone.rename("Checkout B", now=_LATER)
    assert renamed.name == "Checkout B"
    assert renamed.updated_at == _LATER
    assert zone.name == "Checkout A"  # original untouched


def test_disable_enable_toggle() -> None:
    zone = _zone()
    disabled = zone.disable(now=_LATER)
    assert disabled.status is ZoneStatus.DISABLED
    assert disabled.is_enabled is False
    enabled = disabled.enable(now=_LATER)
    assert enabled.status is ZoneStatus.ACTIVE


def test_enable_is_idempotent() -> None:
    zone = _zone()
    assert zone.enable(now=_LATER) is zone


def test_with_polygon_replaces_geometry() -> None:
    zone = _zone()
    new_polygon = ZonePolygon(
        [ZonePoint(0, 0), ZonePoint(4, 0), ZonePoint(4, 4)]
    )
    updated = zone.with_polygon(new_polygon, now=_LATER)
    assert updated.area() == pytest.approx(8.0)
    assert updated.updated_at == _LATER


def test_with_type_changes_purpose() -> None:
    zone = _zone()
    assert zone.with_type(ZoneType.QUEUE, now=_LATER).type is ZoneType.QUEUE
