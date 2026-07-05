"""
projects/factory.py
-------------------
Composition helper for the Projects context: build a
:class:`~projects.service.ProjectService` bound to a session.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from identity.ports.clock import Clock

from projects.repository import (
    SqlProjectMemberRepository,
    SqlProjectRepository,
)
from projects.service import ProjectService


def build_project_service(session: Session, *, clock: Clock) -> ProjectService:
    """Build a :class:`ProjectService` bound to ``session``."""
    return ProjectService(
        projects=SqlProjectRepository(session),
        members=SqlProjectMemberRepository(session),
        clock=clock,
    )


__all__ = ["build_project_service"]
