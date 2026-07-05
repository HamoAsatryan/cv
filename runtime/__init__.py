"""
runtime
=======
The Platform Runtime Integration layer: the live, end-to-end composition of every
frozen subsystem into one running application.

This layer introduces **no new architecture**. It only *composes* the existing
modules — through their public factories, never their internals — and owns the
things a running platform needs that no single subsystem owns on its own:

* **platform startup / shutdown** — bring every subsystem up in dependency order
  on one shared :class:`~event_bus.EventBus`, and take it down cleanly;
* **camera & processing-job lifecycle** — supervise the live sources and pipelines;
* **health supervision** — continuously probe storage, analytics, realtime,
  cameras and processing;
* **recovery** — restart a crashed processing job per its camera's reconnect
  policy;
* **automatic dependency wiring** — a single object graph assembled from the
  published factories.

Runtime flow (all on one bus)::

    Organization → Project → Camera → Processing Job → Frame Source → Pipeline
        → EventBus → Storage → Analytics → Dashboard → Business → Recommendations

Public surface:

* :class:`RuntimeManager` — automatic dependency wiring of the composition roots.
* :class:`CameraSupervisor` / :class:`ProcessingSupervisor` /
  :class:`HealthSupervisor` — the live-lifecycle supervisors.
* :class:`PlatformRuntime` (+ :func:`build_platform_runtime`) — the top-level
  lifecycle facade.
* :class:`RuntimeConfig` — the declarative composition.
* :mod:`runtime.models` value objects and :mod:`runtime.errors` exceptions.
"""

from __future__ import annotations

from runtime.config import DEFAULT_HEALTH_INTERVAL_SECONDS, RuntimeConfig
from runtime.errors import (
    PlatformRuntimeError,
    RuntimeLifecycleError,
    RuntimeStartupError,
)
from runtime.manager import RuntimeManager
from runtime.models import (
    ComponentHealth,
    ComponentStatus,
    HealthReport,
    RuntimeStatus,
)
from runtime.platform_runtime import PlatformRuntime, build_platform_runtime
from runtime.supervisors import (
    CameraSupervisor,
    HealthSupervisor,
    ProcessingSupervisor,
)

__all__ = [
    # Configuration
    "RuntimeConfig",
    "DEFAULT_HEALTH_INTERVAL_SECONDS",
    # Errors
    "PlatformRuntimeError",
    "RuntimeLifecycleError",
    "RuntimeStartupError",
    # Value objects
    "ComponentStatus",
    "ComponentHealth",
    "HealthReport",
    "RuntimeStatus",
    # Wiring / supervision
    "RuntimeManager",
    "CameraSupervisor",
    "ProcessingSupervisor",
    "HealthSupervisor",
    # Facade
    "PlatformRuntime",
    "build_platform_runtime",
]
