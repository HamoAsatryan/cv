"""
processing/cv/errors.py
-----------------------
Domain-typed exceptions for the Computer Vision runtime adapters.

Every CV-adapter failure is a subclass of the existing
:class:`processing.errors.ProcessingError`, so the Processing context keeps a
single catchable base and the presentation layer needs no new mapping. The CV
layer only *adds* leaves to the frozen hierarchy; it never modifies it.

Hierarchy::

    ProcessingError                 (frozen base)
    └── CVRuntimeError              (any CV-adapter failure)
        ├── FrameSourceError        (opening/reading a real frame source failed)
        ├── DetectorError           (loading/running the detector failed)
        └── DependencyMissingError  (an optional CV dependency is not installed)
"""

from __future__ import annotations

from processing.errors import ProcessingError

__all__ = [
    "CVRuntimeError",
    "FrameSourceError",
    "DetectorError",
    "DependencyMissingError",
]


class CVRuntimeError(ProcessingError):
    """Base class for every failure raised by the CV runtime adapters."""


class FrameSourceError(CVRuntimeError):
    """A real frame source could not be opened or read."""


class DetectorError(CVRuntimeError):
    """A detector back-end failed to load or run inference."""


class DependencyMissingError(CVRuntimeError):
    """
    An optional heavy CV dependency (OpenCV, Ultralytics, supervision) is
    required by the requested adapter but is not installed.

    Raised lazily — only when the adapter is actually opened/run — so importing
    the CV package and composing pipelines never requires the heavy stack.
    """

    def __init__(self, package: str, *, purpose: str) -> None:
        self.package = package
        self.purpose = purpose
        super().__init__(
            f"the optional dependency {package!r} is required for {purpose} "
            f"but is not installed; install it (e.g. `pip install {package}`) "
            "to use this adapter"
        )
