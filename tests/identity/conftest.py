"""
tests/identity/conftest.py
--------------------------
Shared fixtures for the Identity unit/integration tests.

Every fixture wires the **real** identity components (real Argon2 hasher with
cheap test parameters, real JWT service, real in-memory SQLite via SQLAlchemy) —
no mocks. A :class:`FakeClock` gives deterministic, advanceable time for
expiry/rotation tests.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

# Ensure every ORM model is registered on the shared metadata.
import identity.infrastructure.models  # noqa: F401
import organizations.orm  # noqa: F401
import projects.orm  # noqa: F401
from identity.config import IdentityConfig
from identity.factory import IdentityComponents, build_identity
from identity.ports.clock import Clock


class FakeClock(Clock):
    """A controllable clock for deterministic time in tests."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2026, 1, 1, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        """Move the clock forward by ``seconds``."""
        self._now = self._now + timedelta(seconds=seconds)


@pytest.fixture
def clock() -> FakeClock:
    """A fake clock frozen at a fixed instant."""
    return FakeClock()


@pytest.fixture
def config() -> IdentityConfig:
    """A fast, in-memory identity configuration."""
    return IdentityConfig.for_testing()


@pytest.fixture
def components(
    config: IdentityConfig, clock: FakeClock
) -> Iterator[IdentityComponents]:
    """Real identity components over an in-memory database with a fake clock."""
    comp = build_identity(config, clock=clock)
    comp.database.create_all()
    try:
        yield comp
    finally:
        comp.database.dispose()


@pytest.fixture
def session(components: IdentityComponents) -> Iterator[Session]:
    """A session bound to the in-memory database."""
    s = components.database.session()
    try:
        yield s
    finally:
        s.close()
