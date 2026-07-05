"""
api
---
The Application Layer: a REST adapter over the Retail Intelligence Platform
(PLATFORM_ARCHITECTURE §1.6 "UI Layer", realised as a read-only JSON API).

This package is a **pure adapter** over
:class:`~composition.RetailIntelligencePlatform`. It exposes the platform's
dashboard, analytics, business-rule, and recommendation capabilities as HTTP
endpoints and does nothing else: it computes no analytics, evaluates no rule,
generates no recommendation, and never touches storage or any subsystem
internal. Every response is a projection of a value object the platform itself
produced.

Architecture (Clean Architecture / SOLID):

* **Dependency inversion** — routers depend on the platform's public
  abstractions, injected via FastAPI dependencies (:mod:`api.dependencies`);
  never on a concrete subsystem.
* **Single responsibility** — request models (:mod:`api.models`) translate the
  request, response schemas (:mod:`api.schemas`) project the result, routers
  (:mod:`api.routers`) only delegate, and the factory (:mod:`api.factory`) owns
  the platform lifecycle.
* **No global singletons** — :func:`~api.factory.create_app` builds an
  independent app each call, with the platform living on ``app.state``.

Public entry points:

* :func:`~api.factory.create_app` — build a wired application;
* :data:`api.app.app` — the default ASGI application for serving;
* :class:`~api.config.ApiSettings` — presentation settings.
"""

from __future__ import annotations

from api.config import API_VERSION, PLATFORM_VERSION, ApiSettings
from api.factory import create_app

__all__ = [
    "create_app",
    "ApiSettings",
    "API_VERSION",
    "PLATFORM_VERSION",
]
