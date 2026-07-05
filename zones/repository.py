"""
zones/repository.py
-------------------
The SQLAlchemy adapter implementing the Zones persistence port, bound to a
request session and mapping ORM rows to the framework-free
:class:`~zones.domain.Zone` aggregate (and back).
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from identity.infrastructure.mapping import ensure_utc

from zones.domain import (
    Zone,
    ZonePolygon,
    ZoneSettings,
    ZoneShape,
    ZoneStatus,
    ZoneType,
)
from zones.orm import ZoneORM
from zones.ports import ZoneRepository


def _to_zone(row: ZoneORM) -> Zone:
    return Zone(
        zone_id=UUID(row.id),
        camera_id=UUID(row.camera_id),
        name=row.name,
        type=ZoneType(row.type),
        polygon=ZonePolygon.from_list(list(row.polygon)),
        shape=ZoneShape(row.shape),
        status=ZoneStatus(row.status),
        settings=ZoneSettings.from_dict(dict(row.settings)),
        created_at=ensure_utc(row.created_at),
        updated_at=ensure_utc(row.updated_at),
    )


class SqlZoneRepository(ZoneRepository):
    """A SQLAlchemy-backed zone repository."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, zone: Zone) -> None:
        self._session.add(
            ZoneORM(
                id=str(zone.zone_id),
                camera_id=str(zone.camera_id),
                name=zone.name,
                type=zone.type.value,
                shape=zone.shape.value,
                status=zone.status.value,
                polygon=zone.polygon.to_list(),
                settings=zone.settings.to_dict(),
                created_at=zone.created_at,
                updated_at=zone.updated_at,
            )
        )
        self._session.flush()

    def get(self, zone_id: UUID) -> Zone | None:
        row = self._session.get(ZoneORM, str(zone_id))
        return _to_zone(row) if row is not None else None

    def get_by_name(self, camera_id: UUID, name: str) -> Zone | None:
        stmt = select(ZoneORM).where(
            ZoneORM.camera_id == str(camera_id),
            ZoneORM.name == name,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_zone(row) if row is not None else None

    def exists_by_name(self, camera_id: UUID, name: str) -> bool:
        stmt = select(ZoneORM.id).where(
            ZoneORM.camera_id == str(camera_id),
            ZoneORM.name == name,
        )
        return self._session.execute(stmt).first() is not None

    def update(self, zone: Zone) -> None:
        stmt = (
            update(ZoneORM)
            .where(ZoneORM.id == str(zone.zone_id))
            .values(
                name=zone.name,
                type=zone.type.value,
                shape=zone.shape.value,
                status=zone.status.value,
                polygon=zone.polygon.to_list(),
                settings=zone.settings.to_dict(),
                updated_at=zone.updated_at,
            )
        )
        self._session.execute(stmt)

    def remove(self, zone_id: UUID) -> None:
        stmt = delete(ZoneORM).where(ZoneORM.id == str(zone_id))
        self._session.execute(stmt)

    def list_for_camera(self, camera_id: UUID) -> list[Zone]:
        stmt = (
            select(ZoneORM)
            .where(ZoneORM.camera_id == str(camera_id))
            .order_by(ZoneORM.created_at)
        )
        return [_to_zone(row) for row in self._session.execute(stmt).scalars()]


__all__ = ["SqlZoneRepository"]
