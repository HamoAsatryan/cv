"""
dashboard.ports
---------------
The stable core of the Dashboard Layer: the dashboard abstraction
(``Dashboard``), its immutable value objects (``DashboardSnapshot``,
``ComponentStatus``, ``DashboardSection``), and the dashboard error hierarchy.

This package depends only on the Analytics Engine's public abstractions (via the
value objects composed into ``DashboardSnapshot``) and defines the seam that
dashboard consumers — a future Web UI / REST API (PLATFORM_ARCHITECTURE §1.6) —
program against. It contains no storage, database, analytics-implementation, or
event-bus code; the dependency direction points inward.
"""

from __future__ import annotations

from dashboard.ports.dashboard import Dashboard
from dashboard.ports.errors import (
    DashboardConfigurationError,
    DashboardDataError,
    DashboardError,
)
from dashboard.ports.models import (
    ALL_SECTIONS,
    CORE_SECTIONS,
    ComponentStatus,
    DashboardSection,
    DashboardSnapshot,
    worst_status,
)

__all__ = [
    "Dashboard",
    "DashboardError",
    "DashboardConfigurationError",
    "DashboardDataError",
    "ComponentStatus",
    "worst_status",
    "DashboardSection",
    "CORE_SECTIONS",
    "ALL_SECTIONS",
    "DashboardSnapshot",
]
