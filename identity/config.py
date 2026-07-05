"""
identity/config.py
------------------
The Identity layer's immutable configuration model.

:class:`IdentityConfig` is a frozen Pydantic v2 model: it validates its own
inputs, carries no behaviour, and is *injected* wherever needed — there is no
module-level singleton and no environment access sprinkled through the code.
The factory turns one of these into a fully-wired set of services.

It holds only what the Identity layer itself owns: the JWT signing secret and
token lifetimes, the Argon2 cost parameters, and the database URL. It knows
nothing about the frozen analytics platform.
"""

from __future__ import annotations

import os

from pydantic import BaseModel, ConfigDict, Field

from identity.errors import IdentityConfigurationError

#: Default access-token lifetime: 15 minutes (short-lived, refreshed often).
DEFAULT_ACCESS_TTL_SECONDS: int = 15 * 60

#: Default refresh-token lifetime: 7 days.
DEFAULT_REFRESH_TTL_SECONDS: int = 7 * 24 * 60 * 60

#: Default database URL: a local SQLite file, portable to PostgreSQL by config.
DEFAULT_DATABASE_URL: str = "sqlite+pysqlite:///identity.db"

#: The JWT ``iss`` claim identifying the token authority.
DEFAULT_ISSUER: str = "retail-intelligence-identity"


class IdentityConfig(BaseModel):
    """
    Immutable identity configuration.

    Attributes:
        jwt_secret: The HMAC signing secret for access tokens and refresh-token
            hashing. Must be non-empty and reasonably long.
        jwt_algorithm: The JWT signing algorithm (defaults to ``HS256``).
        jwt_issuer: The ``iss`` claim value.
        access_token_ttl_seconds: Access-token lifetime.
        refresh_token_ttl_seconds: Refresh-token lifetime.
        database_url: SQLAlchemy database URL (SQLite by default; a PostgreSQL
            URL is a drop-in replacement).
        argon2_time_cost: Argon2 iterations.
        argon2_memory_cost: Argon2 memory in KiB.
        argon2_parallelism: Argon2 parallelism (lanes/threads).
        argon2_hash_len: Length of the derived hash in bytes.
        argon2_salt_len: Length of the random salt in bytes.
    """

    model_config = ConfigDict(frozen=True)

    jwt_secret: str = Field(min_length=16)
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = DEFAULT_ISSUER
    access_token_ttl_seconds: int = Field(
        default=DEFAULT_ACCESS_TTL_SECONDS, gt=0
    )
    refresh_token_ttl_seconds: int = Field(
        default=DEFAULT_REFRESH_TTL_SECONDS, gt=0
    )
    database_url: str = DEFAULT_DATABASE_URL

    argon2_time_cost: int = Field(default=3, gt=0)
    argon2_memory_cost: int = Field(default=65536, gt=0)
    argon2_parallelism: int = Field(default=4, gt=0)
    argon2_hash_len: int = Field(default=32, gt=0)
    argon2_salt_len: int = Field(default=16, gt=0)

    @classmethod
    def for_testing(cls) -> "IdentityConfig":
        """
        Build a deterministic, fast configuration for tests.

        Uses an in-memory SQLite database, a fixed test secret, and cheap Argon2
        parameters so the suite stays quick while exercising the real code
        paths.
        """
        return cls(
            jwt_secret="test-secret-key-do-not-use-in-production",
            database_url="sqlite+pysqlite:///:memory:",
            argon2_time_cost=1,
            argon2_memory_cost=8,
            argon2_parallelism=1,
        )

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "IdentityConfig":
        """
        Build a configuration from environment variables (prefix ``RIP_IDENTITY_``).

        Recognised keys: ``RIP_IDENTITY_JWT_SECRET`` (required),
        ``RIP_IDENTITY_JWT_ALGORITHM``, ``RIP_IDENTITY_JWT_ISSUER``,
        ``RIP_IDENTITY_ACCESS_TTL``, ``RIP_IDENTITY_REFRESH_TTL``,
        ``RIP_IDENTITY_DATABASE_URL``.

        Raises:
            IdentityConfigurationError: The required secret is missing or a
                numeric value is malformed.
        """
        env = environ if environ is not None else dict(os.environ)
        secret = env.get("RIP_IDENTITY_JWT_SECRET")
        if not secret:
            raise IdentityConfigurationError(
                "RIP_IDENTITY_JWT_SECRET must be set to configure identity"
            )
        overrides: dict[str, object] = {"jwt_secret": secret}
        if "RIP_IDENTITY_JWT_ALGORITHM" in env:
            overrides["jwt_algorithm"] = env["RIP_IDENTITY_JWT_ALGORITHM"]
        if "RIP_IDENTITY_JWT_ISSUER" in env:
            overrides["jwt_issuer"] = env["RIP_IDENTITY_JWT_ISSUER"]
        if "RIP_IDENTITY_DATABASE_URL" in env:
            overrides["database_url"] = env["RIP_IDENTITY_DATABASE_URL"]
        _int_override(env, "RIP_IDENTITY_ACCESS_TTL", "access_token_ttl_seconds", overrides)
        _int_override(env, "RIP_IDENTITY_REFRESH_TTL", "refresh_token_ttl_seconds", overrides)
        try:
            return cls.model_validate(overrides)
        except ValueError as exc:  # pydantic validation failure
            raise IdentityConfigurationError(str(exc)) from exc


def _int_override(
    env: dict[str, str],
    env_key: str,
    field: str,
    overrides: dict[str, object],
) -> None:
    """Parse an optional integer env var into ``overrides``."""
    if env_key not in env:
        return
    try:
        overrides[field] = int(env[env_key])
    except ValueError as exc:
        raise IdentityConfigurationError(
            f"{env_key} must be an integer: {exc}"
        ) from exc


__all__ = [
    "IdentityConfig",
    "DEFAULT_ACCESS_TTL_SECONDS",
    "DEFAULT_REFRESH_TTL_SECONDS",
    "DEFAULT_DATABASE_URL",
    "DEFAULT_ISSUER",
]
