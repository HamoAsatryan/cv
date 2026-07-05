"""Unit tests for the Argon2 password hasher adapter."""

from __future__ import annotations

from identity.security.argon2_hasher import Argon2PasswordHasher


def _hasher() -> Argon2PasswordHasher:
    return Argon2PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


def test_hash_is_not_plaintext_and_is_salted() -> None:
    hasher = _hasher()
    h1 = hasher.hash("correct horse battery staple")
    h2 = hasher.hash("correct horse battery staple")
    assert h1 != "correct horse battery staple"
    # Different salts → different hashes for the same password.
    assert h1 != h2
    assert h1.startswith("$argon2")


def test_verify_accepts_correct_password() -> None:
    hasher = _hasher()
    hashed = hasher.hash("s3cret-password")
    assert hasher.verify("s3cret-password", hashed) is True


def test_verify_rejects_wrong_password_without_raising() -> None:
    hasher = _hasher()
    hashed = hasher.hash("s3cret-password")
    assert hasher.verify("not-the-password", hashed) is False


def test_verify_rejects_garbage_hash() -> None:
    hasher = _hasher()
    assert hasher.verify("whatever", "not-a-valid-argon2-hash") is False


def test_needs_rehash_true_for_stronger_params() -> None:
    weak = Argon2PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    strong = Argon2PasswordHasher(time_cost=4, memory_cost=64, parallelism=2)
    hashed = weak.hash("pw")
    assert strong.needs_rehash(hashed) is True
    assert weak.needs_rehash(weak.hash("pw")) is False
