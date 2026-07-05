"""
composition
-----------
The platform's **composition root** (PLATFORM_ARCHITECTURE §4/§5; the wiring the
Storage design defers to the composition root, STORAGE_SYSTEM_DESIGN.md §22).

This package is the single place the whole platform is assembled. It wires the
seven subsystems into one running application through *only* their public
factory interfaces, injects each one's dependencies, and owns their full
lifecycle:

    Camera Processing → EventBus → Storage → Analytics
        → Dashboard / Business Rules → Recommendations

Delivered here:

* :class:`RetailIntelligencePlatform` — the composition root that constructs,
  injects, and owns every subsystem, with clean startup, graceful shutdown, and
  a pure-orchestration :meth:`~RetailIntelligencePlatform.analyze` pass;
* :func:`build_platform` — a convenience constructor;
* :class:`PlatformConfig` / :class:`SubsystemToggles` — the declarative
  configuration that enables / disables and tunes each subsystem;
* :class:`PlatformAnalysis` — the immutable bundle of one end-to-end read pass;
* the composition-root :class:`PlatformError` hierarchy.

The composition root contains no business logic, computes no analytics, and
never duplicates a factory's wiring — it only composes and orchestrates.
"""

from __future__ import annotations

from composition.config import PlatformConfig, SubsystemToggles
from composition.errors import (
    PlatformConfigurationError,
    PlatformError,
    PlatformLifecycleError,
)
from composition.platform import (
    PlatformAnalysis,
    RetailIntelligencePlatform,
    build_platform,
)

__all__ = [
    "RetailIntelligencePlatform",
    "build_platform",
    "PlatformAnalysis",
    "PlatformConfig",
    "SubsystemToggles",
    "PlatformError",
    "PlatformConfigurationError",
    "PlatformLifecycleError",
]
