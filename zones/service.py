"""
zones/service.py
----------------
The :class:`ZoneService` — the zone lifecycle and configuration use cases.

The service owns no session (the caller's unit of work does) and performs no
I/O beyond the injected :class:`~zones.ports.ZoneRepository` and
:class:`~identity.ports.clock.Clock`. It enforces the context's invariants —
a zone name is unique within its camera, and its geometry is valid — and
translates violations into the context's domain-typed errors.

It deliberately does **not** integrate with Processing or Analytics: it persists
the logical geometry of a store, ready for those subsystems to consume later
through the :class:`~zones.domain.Zone` aggregate's geometry surface.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID, uuid4

from identity.ports.clock import Clock

from zones.domain import (
    Zone,
    ZonePolygon,
    ZoneSettings,
    ZoneShape,
    ZoneStatus,
    ZoneType,
)
from zones.errors import ZoneAlreadyExistsError, ZoneNotFoundError
from zones.ports import ZoneRepository

#: A pure state transition: ``(zone, now) -> new zone``.
_Transition = Callable[[Zone, datetime], Zone]

#: Upper bound on generated clone-name suffixes before giving up.
_MAX_CLONE_ATTEMPTS = 1000


class ZoneService:
    """Zone lifecycle, configuration, and cloning use cases."""

    def __init__(self, *, zones: ZoneRepository, clock: Clock) -> None:
        self._zones = zones
        self._clock = clock

    # ── Creation / retrieval ──────────────────────────────────────────────
    def create(
        self,
        *,
        camera_id: UUID,
        name: str,
        type: ZoneType,
        polygon: ZonePolygon,
        shape: ZoneShape = ZoneShape.POLYGON,
        settings: ZoneSettings | None = None,
        enabled: bool = True,
    ) -> Zone:
        """
        Create a zone on a camera.

        The zone starts ``ACTIVE`` when ``enabled`` or ``DISABLED`` otherwise.

        Raises:
            ZoneAlreadyExistsError: The name is taken on the camera.
            ValueError: The name is blank or the polygon/coordinates are invalid.
        """
        cleaned = name.strip()
        if not cleaned:
            raise ValueError("zone name must not be empty")
        if self._zones.exists_by_name(camera_id, cleaned):
            raise ZoneAlreadyExistsError(
                f"zone name {cleaned!r} is already taken on this camera"
            )
        now = self._clock.now()
        zone = Zone(
            zone_id=uuid4(),
            camera_id=camera_id,
            name=cleaned,
            type=type,
            polygon=polygon,
            shape=shape,
            status=ZoneStatus.ACTIVE if enabled else ZoneStatus.DISABLED,
            settings=settings if settings is not None else ZoneSettings(),
            created_at=now,
            updated_at=now,
        )
        self._zones.add(zone)
        return zone

    def get(self, zone_id: UUID) -> Zone:
        """
        Return the zone with ``zone_id``.

        Raises:
            ZoneNotFoundError: No such zone.
        """
        zone = self._zones.get(zone_id)
        if zone is None:
            raise ZoneNotFoundError(f"no zone with id {zone_id}")
        return zone

    def list_for_camera(self, camera_id: UUID) -> list[Zone]:
        """Return every zone belonging to a camera."""
        return self._zones.list_for_camera(camera_id)

    # ── Configuration ─────────────────────────────────────────────────────
    def update(
        self,
        zone_id: UUID,
        *,
        name: str | None = None,
        type: ZoneType | None = None,
        polygon: ZonePolygon | None = None,
        settings: ZoneSettings | None = None,
        enabled: bool | None = None,
    ) -> Zone:
        """
        Apply a partial update to a zone and persist it.

        Only the supplied fields change. Renaming to a name already used by
        another zone on the same camera is rejected. Toggling ``enabled`` drives
        the enable/disable lifecycle transition.

        Raises:
            ZoneNotFoundError: No such zone.
            ZoneAlreadyExistsError: The new name collides on the camera.
            ValueError: A new name is blank or a new polygon is invalid.
        """
        zone = self.get(zone_id)
        now = self._clock.now()

        if name is not None:
            cleaned = name.strip()
            if not cleaned:
                raise ValueError("zone name must not be empty")
            if cleaned != zone.name and self._zones.exists_by_name(
                zone.camera_id, cleaned
            ):
                raise ZoneAlreadyExistsError(
                    f"zone name {cleaned!r} is already taken on this camera"
                )
            zone = zone.rename(cleaned, now=now)

        if type is not None:
            zone = zone.with_type(type, now=now)

        if polygon is not None:
            zone = zone.with_polygon(polygon, now=now)

        if settings is not None:
            zone = zone.with_settings(settings, now=now)

        if enabled is not None:
            zone = zone.enable(now=now) if enabled else zone.disable(now=now)

        self._zones.update(zone)
        return zone

    def delete(self, zone_id: UUID) -> None:
        """
        Delete a zone.

        Raises:
            ZoneNotFoundError: No such zone.
        """
        self.get(zone_id)  # existence check (404 semantics)
        self._zones.remove(zone_id)

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def enable(self, zone_id: UUID) -> Zone:
        """Enable a zone (``DISABLED`` → ``ACTIVE``)."""
        return self._transition(zone_id, lambda z, now: z.enable(now=now))

    def disable(self, zone_id: UUID) -> Zone:
        """Disable a zone (``ACTIVE`` → ``DISABLED``)."""
        return self._transition(zone_id, lambda z, now: z.disable(now=now))

    # ── Cloning ───────────────────────────────────────────────────────────
    def clone(self, zone_id: UUID, *, name: str | None = None) -> Zone:
        """
        Duplicate a zone on the same camera.

        The clone copies the source's type, geometry, shape, and settings. When
        ``name`` is omitted a unique ``"<name> (copy)"`` name is generated; when
        supplied it must not already be taken on the camera. The clone always
        starts ``ACTIVE``.

        Raises:
            ZoneNotFoundError: No such source zone.
            ZoneAlreadyExistsError: An explicit ``name`` is already taken.
            ValueError: An explicit ``name`` is blank.
        """
        source = self.get(zone_id)
        target_name = (
            name.strip()
            if name is not None
            else self._unique_clone_name(source.camera_id, source.name)
        )
        if name is not None and not target_name:
            raise ValueError("zone name must not be empty")
        return self.create(
            camera_id=source.camera_id,
            name=target_name,
            type=source.type,
            polygon=source.polygon,
            shape=source.shape,
            settings=source.settings,
            enabled=True,
        )

    def _unique_clone_name(self, camera_id: UUID, base_name: str) -> str:
        """Return a not-yet-used ``"<base> (copy[ n])"`` name for the camera."""
        candidate = f"{base_name} (copy)"
        if not self._zones.exists_by_name(camera_id, candidate):
            return candidate
        for suffix in range(2, _MAX_CLONE_ATTEMPTS + 2):
            candidate = f"{base_name} (copy {suffix})"
            if not self._zones.exists_by_name(camera_id, candidate):
                return candidate
        raise ZoneAlreadyExistsError(
            f"could not generate a unique clone name for {base_name!r}"
        )

    # ── Internals ─────────────────────────────────────────────────────────
    def _transition(self, zone_id: UUID, apply: _Transition) -> Zone:
        zone = self.get(zone_id)
        updated = apply(zone, self._clock.now())
        self._zones.update(updated)
        return updated


__all__ = ["ZoneService"]
