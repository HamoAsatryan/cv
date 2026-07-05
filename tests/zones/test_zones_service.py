"""Integration tests for the ZoneService over a real in-memory database."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from zones.domain import (
    Zone,
    ZonePoint,
    ZonePolygon,
    ZoneSettings,
    ZoneStatus,
    ZoneType,
)
from zones.errors import ZoneAlreadyExistsError, ZoneNotFoundError
from zones.service import ZoneService


def _polygon(size: float = 10.0) -> ZonePolygon:
    return ZonePolygon(
        [
            ZonePoint(0, 0),
            ZonePoint(size, 0),
            ZonePoint(size, size),
            ZonePoint(0, size),
        ]
    )


def _create(service: ZoneService, session: Session, **overrides: object) -> Zone:
    camera_id = overrides.pop("camera_id", uuid4())
    kwargs: dict[str, object] = {
        "camera_id": camera_id,
        "name": "Checkout A",
        "type": ZoneType.CHECKOUT,
        "polygon": _polygon(),
    }
    kwargs.update(overrides)
    zone = service.create(**kwargs)  # type: ignore[arg-type]
    session.commit()
    return zone


def test_create_persists_and_defaults_to_active(
    service: ZoneService, session: Session
) -> None:
    zone = _create(service, session)
    assert zone.status is ZoneStatus.ACTIVE
    fetched = service.get(zone.zone_id)
    assert fetched.name == "Checkout A"
    assert fetched.type is ZoneType.CHECKOUT
    assert fetched.area() == pytest.approx(100.0)


def test_create_disabled(service: ZoneService, session: Session) -> None:
    zone = _create(service, session, enabled=False)
    assert zone.status is ZoneStatus.DISABLED
    assert zone.is_enabled is False


def test_name_unique_within_camera_only(
    service: ZoneService, session: Session
) -> None:
    camera = uuid4()
    _create(service, session, camera_id=camera, name="Z")
    # Same name on a different camera is fine.
    _create(service, session, camera_id=uuid4(), name="Z")
    # But a duplicate on the same camera is rejected.
    with pytest.raises(ZoneAlreadyExistsError):
        _create(service, session, camera_id=camera, name="Z")


def test_get_unknown_raises(service: ZoneService) -> None:
    with pytest.raises(ZoneNotFoundError):
        service.get(uuid4())


def test_update_partial_fields(service: ZoneService, session: Session) -> None:
    zone = _create(service, session)
    updated = service.update(
        zone.zone_id,
        name="Checkout B",
        settings=ZoneSettings(color="#00FF00", priority=3),
    )
    session.commit()
    assert updated.name == "Checkout B"
    assert updated.settings.priority == 3
    assert updated.type is zone.type  # untouched


def test_update_polygon_changes_geometry(
    service: ZoneService, session: Session
) -> None:
    zone = _create(service, session)
    updated = service.update(zone.zone_id, polygon=_polygon(size=5.0))
    session.commit()
    assert updated.area() == pytest.approx(25.0)


def test_update_enabled_toggles_status(
    service: ZoneService, session: Session
) -> None:
    zone = _create(service, session)
    disabled = service.update(zone.zone_id, enabled=False)
    session.commit()
    assert disabled.status is ZoneStatus.DISABLED
    enabled = service.update(zone.zone_id, enabled=True)
    session.commit()
    assert enabled.status is ZoneStatus.ACTIVE


def test_rename_collision_rejected(service: ZoneService, session: Session) -> None:
    camera = uuid4()
    _create(service, session, camera_id=camera, name="A")
    b = _create(service, session, camera_id=camera, name="B")
    with pytest.raises(ZoneAlreadyExistsError):
        service.update(b.zone_id, name="A")


def test_enable_disable_lifecycle(service: ZoneService, session: Session) -> None:
    zone = _create(service, session)
    assert service.disable(zone.zone_id).status is ZoneStatus.DISABLED
    session.commit()
    assert service.enable(zone.zone_id).status is ZoneStatus.ACTIVE
    session.commit()


def test_delete(service: ZoneService, session: Session) -> None:
    zone = _create(service, session)
    service.delete(zone.zone_id)
    session.commit()
    with pytest.raises(ZoneNotFoundError):
        service.get(zone.zone_id)


def test_delete_unknown_raises(service: ZoneService) -> None:
    with pytest.raises(ZoneNotFoundError):
        service.delete(uuid4())


def test_list_for_camera(service: ZoneService, session: Session) -> None:
    camera = uuid4()
    _create(service, session, camera_id=camera, name="A")
    _create(service, session, camera_id=camera, name="B")
    _create(service, session, camera_id=uuid4(), name="C")
    listed = service.list_for_camera(camera)
    assert {z.name for z in listed} == {"A", "B"}


# ── Cloning ─────────────────────────────────────────────────────────────────
def test_clone_generates_unique_copy_name(
    service: ZoneService, session: Session
) -> None:
    zone = _create(service, session, name="Aisle 1")
    clone = service.clone(zone.zone_id)
    session.commit()
    assert clone.name == "Aisle 1 (copy)"
    assert clone.zone_id != zone.zone_id
    assert clone.camera_id == zone.camera_id
    assert clone.area() == pytest.approx(zone.area())


def test_clone_twice_increments_suffix(
    service: ZoneService, session: Session
) -> None:
    zone = _create(service, session, name="Aisle 1")
    first = service.clone(zone.zone_id)
    session.commit()
    second = service.clone(zone.zone_id)
    session.commit()
    assert first.name == "Aisle 1 (copy)"
    assert second.name == "Aisle 1 (copy 2)"


def test_clone_with_explicit_name(service: ZoneService, session: Session) -> None:
    zone = _create(service, session, name="Aisle 1")
    clone = service.clone(zone.zone_id, name="Aisle 2")
    session.commit()
    assert clone.name == "Aisle 2"


def test_clone_with_taken_name_rejected(
    service: ZoneService, session: Session
) -> None:
    camera = uuid4()
    zone = _create(service, session, camera_id=camera, name="Aisle 1")
    _create(service, session, camera_id=camera, name="Aisle 2")
    with pytest.raises(ZoneAlreadyExistsError):
        service.clone(zone.zone_id, name="Aisle 2")


def test_clone_unknown_raises(service: ZoneService) -> None:
    with pytest.raises(ZoneNotFoundError):
        service.clone(uuid4())
