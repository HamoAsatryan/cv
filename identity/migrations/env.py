"""
identity/migrations/env.py
--------------------------
Alembic migration environment for the Identity & Multi-Tenant Foundation.

It imports every identity/organizations/projects ORM module so the shared
:class:`~identity.infrastructure.database.Base` metadata is fully populated, then
runs migrations against a URL resolved from the ``RIP_IDENTITY_DATABASE_URL``
environment variable (falling back to ``sqlalchemy.url`` in ``alembic.ini``).
This keeps the Identity schema entirely separate from the frozen platform.
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# Importing the ORM modules registers every table on the shared metadata.
import identity.infrastructure.models  # noqa: F401
import organizations.orm  # noqa: F401
import projects.orm  # noqa: F401
from identity.infrastructure.database import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Prefer the environment-configured URL (12-factor); fall back to the ini value.
_env_url = os.environ.get("RIP_IDENTITY_DATABASE_URL")
if _env_url:
    config.set_main_option("sqlalchemy.url", _env_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (emit SQL to a script)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode against a live connection."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
