"""
zones/errors.py
---------------
The Zones context's domain-typed exception hierarchy.

Every failure raised inside the Zone Management module is a subclass of
:class:`ZoneError`, so the presentation layer can catch one base type and map
each variant onto the right HTTP status without ever seeing a raw SQLAlchemy
exception (Dependency Inversion, Clean Architecture). Geometry/coordinate
validation is expressed with the built-in :class:`ValueError` (mapped to
``422`` by the shared handlers), keeping the value objects framework-free.

Hierarchy::

    ZoneError                       (base — all zone failures)
    ├── ZoneNotFoundError           (no such zone)
    └── ZoneAlreadyExistsError      (name already taken within the camera)
"""

from __future__ import annotations


class ZoneError(Exception):
    """Base class for every failure raised by the Zones context."""


class ZoneNotFoundError(ZoneError):
    """No zone matched the supplied identifier."""


class ZoneAlreadyExistsError(ZoneError):
    """A zone with the supplied name already exists on the camera."""


__all__ = [
    "ZoneError",
    "ZoneNotFoundError",
    "ZoneAlreadyExistsError",
]
