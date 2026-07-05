"""
runtime.api
-----------
The REST control plane for the Platform Runtime.

Exposes the runtime lifecycle over HTTP — ``GET /runtime``, ``POST
/runtime/start``, ``POST /runtime/stop``, ``POST /runtime/restart`` and ``GET
/runtime/health`` — and mounts the Identity, Organizations, Projects and
Processing routers so a single deployment offers authentication, tenancy,
camera/job management, *and* live-platform control.

The app factory owns a long-lived :class:`~processing.api.container.\
ProcessingContainer` (the identity/auth/tenancy persistence) that survives soft
start/stop/restart, and adopts it into a :class:`~runtime.platform_runtime.\
PlatformRuntime`. That separation is what keeps the control plane authenticable
even while the live data plane is stopped.
"""

from __future__ import annotations

from runtime.api.config import RuntimeApiSettings
from runtime.api.factory import create_runtime_app

__all__ = ["RuntimeApiSettings", "create_runtime_app"]
