"""
notifications/api/app.py
------------------------
The Notification API ASGI entry point.

Exposes a module-level ``app`` for serving with an ASGI server::

    uvicorn notifications.api.app:app --host 0.0.0.0 --port 8004

The container (and its database schema) is built on startup from the
environment: set at least ``RIP_IDENTITY_JWT_SECRET`` (and optionally
``RIP_IDENTITY_DATABASE_URL`` to point at PostgreSQL). Building the container is
deferred to the FastAPI lifespan, so importing this module never touches the
environment or a database.
"""

from __future__ import annotations

from fastapi import FastAPI

from notifications.api.factory import create_notification_app

#: The ASGI application served in production.
app: FastAPI = create_notification_app()

__all__ = ["app"]
