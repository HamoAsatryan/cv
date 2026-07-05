"""
api.routers
-----------
The endpoint routers. Every router is a thin adapter: it translates a request
into the platform's domain terms, delegates to a platform service, and projects
the result onto a response schema. No router contains business logic, computes
analytics, evaluates a rule, or generates a recommendation.
"""

from __future__ import annotations

from api.routers import (
    analytics,
    business,
    dashboard,
    health,
    recommendations,
    system,
)

#: Every router, in the order they are mounted onto the application.
ALL_ROUTERS = (
    health.router,
    dashboard.router,
    analytics.router,
    business.router,
    recommendations.router,
    system.router,
)

__all__ = [
    "health",
    "dashboard",
    "analytics",
    "business",
    "recommendations",
    "system",
    "ALL_ROUTERS",
]
