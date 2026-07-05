"""
api/routers/dashboard.py
------------------------
The ``GET /dashboard`` endpoint.

Delegates directly to the platform's :class:`~dashboard.Dashboard` service,
supporting an optional historical window, source filtering, and section
filtering. The router performs no aggregation itself — the platform produces the
snapshot and the router only projects it onto JSON.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from api.dependencies import DashboardDep
from api.models.params import DashboardParams
from api.schemas.dashboard import DashboardSnapshotSchema

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get(
    "",
    response_model=DashboardSnapshotSchema,
    summary="Aggregated dashboard snapshot",
    description=(
        "Return the platform's aggregated dashboard view. Supports an optional "
        "historical window (`time_from`/`time_to`), source filtering (`source`), "
        "and section filtering (`section`)."
    ),
)
def get_dashboard_snapshot(
    dashboard: DashboardDep,
    params: Annotated[DashboardParams, Query()],
) -> DashboardSnapshotSchema:
    """Return an aggregated :class:`~dashboard.DashboardSnapshot`."""
    sections = tuple(params.section) or None
    snapshot = dashboard.snapshot(params.to_window(), sections=sections)
    return DashboardSnapshotSchema.from_domain(snapshot)


__all__ = ["router"]
