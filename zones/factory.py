"""
zones/factory.py
----------------
Composition helper for the Zones context: build a
:class:`~zones.service.ZoneService` bound to a session.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from identity.ports.clock import Clock

from zones.repository import SqlZoneRepository
from zones.service import ZoneService


def build_zone_service(session: Session, *, clock: Clock) -> ZoneService:
    """Build a :class:`ZoneService` bound to ``session``."""
    return ZoneService(zones=SqlZoneRepository(session), clock=clock)


__all__ = ["build_zone_service"]
