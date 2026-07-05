"""
identity_api.routers
--------------------
The Identity API routers. Each is a thin adapter that validates a request,
delegates to a session-bound service, and projects the result onto a response
schema — no business logic lives here.
"""

from __future__ import annotations

from identity_api.routers import auth, organizations, projects, users

#: Every router, in mount order.
ALL_ROUTERS = (
    auth.router,
    users.router,
    organizations.router,
    projects.router,
)

__all__ = ["auth", "users", "organizations", "projects", "ALL_ROUTERS"]
