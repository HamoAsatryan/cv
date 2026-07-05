"""
runtime.supervisors
--------------------
The Runtime layer's supervisors: the objects that own the *live* lifecycle of
the platform's moving parts, each through the frozen subsystems' public services.

* :class:`~runtime.supervisors.camera.CameraSupervisor` — enumerates and
  supervises cameras across every project (restore, lifecycle, health).
* :class:`~runtime.supervisors.processing.ProcessingSupervisor` — supervises
  processing-job runs: restore-on-startup, lifecycle control, and crash recovery
  according to each camera's reconnect policy.
* :class:`~runtime.supervisors.health.HealthSupervisor` — periodically probes
  storage, analytics, realtime, cameras and processing, and drives recovery.

None of them contain domain logic; they orchestrate the frozen services and
report immutable :mod:`runtime.models` value objects.
"""

from __future__ import annotations

from runtime.supervisors.camera import CameraSupervisor
from runtime.supervisors.health import HealthSupervisor
from runtime.supervisors.processing import ProcessingSupervisor

__all__ = ["CameraSupervisor", "ProcessingSupervisor", "HealthSupervisor"]
