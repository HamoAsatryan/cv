"""
identity/security/argon2_hasher.py
----------------------------------
The default :class:`~identity.ports.password_hasher.PasswordHasher` adapter,
backed by Argon2id (via ``argon2-cffi``).

Argon2id is the memory-hard, salt-per-hash algorithm recommended for password
storage. This adapter is the *only* place the ``argon2`` dependency is imported;
everything above it depends on the ``PasswordHasher`` port, so switching to
bcrypt or tuning cost parameters never ripples outward. A wrong password
returns ``False`` (never raises), and any unexpected library error is
translated so callers never see a raw ``argon2`` exception.
"""

from __future__ import annotations

from argon2 import PasswordHasher as _Argon2Hasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)

from identity.ports.password_hasher import PasswordHasher


class Argon2PasswordHasher(PasswordHasher):
    """
    An Argon2id password hasher.

    Args:
        time_cost: Number of iterations.
        memory_cost: Memory usage in KiB.
        parallelism: Number of parallel lanes.
        hash_len: Length of the derived hash in bytes.
        salt_len: Length of the random salt in bytes.
    """

    def __init__(
        self,
        *,
        time_cost: int = 3,
        memory_cost: int = 65536,
        parallelism: int = 4,
        hash_len: int = 32,
        salt_len: int = 16,
    ) -> None:
        self._hasher = _Argon2Hasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            hash_len=hash_len,
            salt_len=salt_len,
        )

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password: str, hashed: str) -> bool:
        try:
            return self._hasher.verify(hashed, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, hashed: str) -> bool:
        try:
            return self._hasher.check_needs_rehash(hashed)
        except InvalidHashError:
            # An unparseable hash should be replaced on next successful auth.
            return True


__all__ = ["Argon2PasswordHasher"]
