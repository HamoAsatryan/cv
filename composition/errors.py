"""
composition/errors.py
----------------------
The composition root's own error hierarchy.

The composition root wires every subsystem through its public factory interface
and owns their lifecycle; it never runs business logic or analytics. Its failures
are therefore *wiring* and *lifecycle* failures, not domain failures. They are
expressed as a small hierarchy rooted at :class:`PlatformError` so a caller (the
process entry point) can catch every composition-root problem with one
``except`` while the domain-typed failures each subsystem raises (``StorageError``,
``AnalyticsError``, ``BusinessError``, …) keep flowing through unchanged.
"""

from __future__ import annotations


class PlatformError(Exception):
    """Base class for every composition-root failure."""


class PlatformConfigurationError(PlatformError):
    """
    The platform configuration is invalid or internally inconsistent.

    Raised when a subsystem is enabled without the subsystem(s) it depends on
    (e.g. analytics without storage), or a configuration value is unusable.
    """


class PlatformLifecycleError(PlatformError):
    """
    A lifecycle operation was requested in an invalid state.

    Raised when a subsystem is accessed before :meth:`~composition.platform.\
RetailIntelligencePlatform.start`, after :meth:`~composition.platform.\
RetailIntelligencePlatform.close`, or when a disabled subsystem is requested.
    """


__all__ = [
    "PlatformError",
    "PlatformConfigurationError",
    "PlatformLifecycleError",
]
