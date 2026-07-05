"""
identity/infrastructure/database.py
-----------------------------------
The shared SQLAlchemy persistence foundation for the whole Identity &
Multi-Tenant Foundation.

* :class:`Base` is the single declarative base every ORM model in the identity,
  organizations, and projects packages maps against. Sharing one base (and thus
  one ``MetaData`` registry) is what lets foreign keys cross package boundaries
  and lets Alembic and ``create_all`` see every table at once.
* :class:`Database` owns the SQLAlchemy ``Engine`` and a configured
  ``sessionmaker``. It is a stateless *factory* of sessions — not a singleton —
  so the container creates exactly one and injects it. In-memory SQLite is
  wired with a shared static pool so the schema survives across connections
  (essential for tests and the threaded test client).
* :class:`UnitOfWork` gives a request a single transactional ``Session`` with
  commit-on-success / rollback-on-error semantics, so a use case that touches
  users, organizations and projects commits atomically.

Only the infrastructure ring imports SQLAlchemy; the domain and services never
do (Dependency Inversion, Clean Architecture).
"""

from __future__ import annotations

from types import TracebackType
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """The declarative base shared by every identity/org/project ORM model."""


def _engine_kwargs(url: str) -> dict[str, Any]:
    """
    Return engine keyword arguments tuned for the given URL.

    In-memory SQLite needs a :class:`StaticPool` and cross-thread access so a
    single database persists for the lifetime of the process (rather than a
    fresh, empty database per connection).
    """
    kwargs: dict[str, Any] = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url.endswith("sqlite+pysqlite://"):
            kwargs["poolclass"] = StaticPool
    return kwargs


class Database:
    """
    Owns the engine and session factory for one database URL.

    Args:
        url: A SQLAlchemy database URL (SQLite by default; PostgreSQL is a
            drop-in replacement).
        echo: When ``True``, log emitted SQL (development aid).
    """

    def __init__(self, url: str, *, echo: bool = False) -> None:
        self._engine: Engine = create_engine(url, echo=echo, **_engine_kwargs(url))
        self._session_factory = sessionmaker(
            bind=self._engine, expire_on_commit=False, future=True
        )

    @property
    def engine(self) -> Engine:
        """The underlying SQLAlchemy engine."""
        return self._engine

    def create_all(self) -> None:
        """Create every mapped table that does not yet exist."""
        Base.metadata.create_all(self._engine)

    def drop_all(self) -> None:
        """Drop every mapped table (used by tests for a clean slate)."""
        Base.metadata.drop_all(self._engine)

    def session(self) -> Session:
        """Open a new ORM session bound to this database."""
        return self._session_factory()

    def unit_of_work(self) -> "UnitOfWork":
        """Open a :class:`UnitOfWork` over a fresh session."""
        return UnitOfWork(self.session())

    def dispose(self) -> None:
        """Dispose of the engine's connection pool."""
        self._engine.dispose()


class UnitOfWork:
    """
    A transactional scope over a single session.

    Used as a context manager: the session commits when the block exits cleanly
    and rolls back if an exception propagates, and is closed either way. This
    gives multi-aggregate use cases (create org + assign owner membership)
    all-or-nothing atomicity.
    """

    def __init__(self, session: Session) -> None:
        self.session = session

    def commit(self) -> None:
        """Flush and commit the current transaction."""
        self.session.commit()

    def rollback(self) -> None:
        """Roll back the current transaction."""
        self.session.rollback()

    def __enter__(self) -> "UnitOfWork":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            if exc_type is None:
                self.session.commit()
            else:
                self.session.rollback()
        finally:
            self.session.close()


__all__ = ["Base", "Database", "UnitOfWork"]
