"""
cameras/errors.py
-----------------
The Cameras context's domain-typed exception hierarchy.

Every failure raised inside the Camera Management module is a subclass of
:class:`CameraError`, so the presentation layer can catch one base type and map
each variant onto the right HTTP status without ever seeing a raw SQLAlchemy
exception (Dependency Inversion, Clean Architecture).

Hierarchy::

    CameraError                       (base — all camera failures)
    ├── CameraNotFoundError           (no such camera)
    ├── CameraAlreadyExistsError      (name already taken within the project)
    └── CameraStateError              (an illegal lifecycle transition)
"""

from __future__ import annotations


class CameraError(Exception):
    """Base class for every failure raised by the Cameras context."""


class CameraNotFoundError(CameraError):
    """No camera matched the supplied identifier."""


class CameraAlreadyExistsError(CameraError):
    """A camera with the supplied name already exists in the project."""


class CameraStateError(CameraError):
    """The requested lifecycle transition is not allowed from the current state."""


__all__ = [
    "CameraError",
    "CameraNotFoundError",
    "CameraAlreadyExistsError",
    "CameraStateError",
]
