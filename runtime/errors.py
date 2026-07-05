"""
runtime/errors.py
-----------------
The Runtime layer's own error hierarchy.

The Runtime layer composes the frozen subsystems through their public factories
and owns the *live* platform lifecycle (startup, shutdown, camera and processing
supervision, health, recovery). Its failures are therefore composition and
lifecycle failures, not domain failures. They are expressed as a small hierarchy
rooted at :class:`RuntimeError` so a caller (a process entry point or the REST
layer) can catch every runtime-layer problem with one ``except`` while the
domain-typed failures the subsystems raise (``StorageError``, ``CameraError``,
``ProcessingError``, ``PlatformLifecycleError`` …) keep flowing through unchanged.

The base class is intentionally **not** Python's builtin ``RuntimeError``; it is
named :class:`RuntimeError` within this package's namespace only for symmetry
with the other subsystems' error modules, and is always referenced qualified
(``runtime.errors.RuntimeError``) or via the re-export ``PlatformRuntimeError``.
"""

from __future__ import annotations


class PlatformRuntimeError(Exception):
    """Base class for every Runtime-layer failure."""


class RuntimeLifecycleError(PlatformRuntimeError):
    """
    A runtime lifecycle operation was requested in an invalid state.

    Raised when the runtime is used before :meth:`~runtime.platform_runtime.\
PlatformRuntime.start`, after it has been permanently closed, or when a
    supervisor is accessed while the runtime is not running.
    """


class RuntimeStartupError(PlatformRuntimeError):
    """
    A subsystem failed to compose or start during runtime startup.

    Wraps (via ``__cause__``) the underlying subsystem error so the original
    domain-typed failure is never lost.
    """


__all__ = [
    "PlatformRuntimeError",
    "RuntimeLifecycleError",
    "RuntimeStartupError",
]
