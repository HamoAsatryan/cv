"""
identity/ports/password_hasher.py
---------------------------------
The :class:`PasswordHasher` port — the abstraction the authentication service
depends on to hash and verify passwords.

Depending on this interface (rather than on ``argon2`` directly) means the
hashing algorithm is a swappable implementation detail: Argon2 ships as the
default adapter, but bcrypt or a future scheme can be substituted without
touching a single line of the services (Dependency Inversion). The interface is
deliberately tiny (Interface Segregation): hash, verify, and an optional
"should this be re-hashed?" probe used to transparently upgrade parameters.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class PasswordHasher(ABC):
    """Hashes and verifies passwords with a one-way, salted algorithm."""

    @abstractmethod
    def hash(self, password: str) -> str:
        """
        Return a self-describing hash of ``password`` (algorithm, parameters,
        salt and digest encoded in the returned string).
        """
        raise NotImplementedError

    @abstractmethod
    def verify(self, password: str, hashed: str) -> bool:
        """
        Return whether ``password`` matches the previously produced ``hashed``.

        Implementations must be constant-time with respect to the digest
        comparison and must never raise on a simple mismatch — a wrong password
        returns ``False``.
        """
        raise NotImplementedError

    @abstractmethod
    def needs_rehash(self, hashed: str) -> bool:
        """
        Return whether ``hashed`` was produced with out-of-date parameters and
        should be transparently re-hashed on the next successful verification.
        """
        raise NotImplementedError


__all__ = ["PasswordHasher"]
