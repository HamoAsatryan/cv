"""
api/app.py
----------
The ASGI entry point.

Exposes a module-level ``app`` built with all-default settings and an
all-defaults platform, for serving with an ASGI server::

    uvicorn api.app:app --host 0.0.0.0 --port 8000

The default platform uses the SQLite + JSON storage backend at ``events.db``
with the dashboard, business, and recommendation subsystems enabled (realtime
is off by default; enable it via a custom ``platform_config`` and
:func:`~api.factory.create_app` for a bespoke deployment).
"""

from __future__ import annotations

from fastapi import FastAPI

from api.factory import create_app

#: The ASGI application served in production.
app: FastAPI = create_app()

__all__ = ["app"]
