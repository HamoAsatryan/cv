"""Unit tests for the JWT / opaque-token service."""

from __future__ import annotations

from uuid import uuid4

import jwt
import pytest

from identity.errors import ExpiredTokenError, InvalidTokenError
from identity.security.jwt_token_service import JwtTokenService


_SECRET = "unit-test-secret-value-at-least-32-bytes-long"


def _service(access_ttl: int = 900) -> JwtTokenService:
    return JwtTokenService(
        secret=_SECRET,
        issuer="test-issuer",
        access_ttl_seconds=access_ttl,
        refresh_ttl_seconds=3600,
    )


def test_issue_and_decode_round_trip() -> None:
    service = _service()
    subject = uuid4()
    token, claims = service.issue_access_token(
        subject=subject, email="a@b.com", is_super_admin=True
    )
    decoded = service.decode_access_token(token)
    assert decoded.subject == subject == claims.subject
    assert decoded.email == "a@b.com"
    assert decoded.is_super_admin is True
    assert decoded.token_id == claims.token_id


def test_expired_access_token_raises() -> None:
    service = _service(access_ttl=-1)  # already expired on issue
    token, _ = service.issue_access_token(
        subject=uuid4(), email="a@b.com", is_super_admin=False
    )
    with pytest.raises(ExpiredTokenError):
        service.decode_access_token(token)


def test_tampered_signature_raises() -> None:
    service = _service()
    token, _ = service.issue_access_token(
        subject=uuid4(), email="a@b.com", is_super_admin=False
    )
    with pytest.raises(InvalidTokenError):
        service.decode_access_token(token + "tampered")


def test_wrong_secret_raises() -> None:
    service = _service()
    other = JwtTokenService(
        secret="a-different-secret-also-32-bytes-plus-padding",
        issuer="test-issuer",
        access_ttl_seconds=900,
        refresh_ttl_seconds=3600,
    )
    token, _ = service.issue_access_token(
        subject=uuid4(), email="a@b.com", is_super_admin=False
    )
    with pytest.raises(InvalidTokenError):
        other.decode_access_token(token)


def test_refresh_token_cannot_be_used_as_access_token() -> None:
    service = _service()
    # Forge a token missing the access 'typ' claim but otherwise valid.
    payload = {
        "sub": str(uuid4()),
        "jti": str(uuid4()),
        "iss": "test-issuer",
        "iat": 1000,
        "exp": 9999999999,
        "typ": "refresh",
    }
    forged = jwt.encode(payload, _SECRET, algorithm="HS256")
    with pytest.raises(InvalidTokenError):
        service.decode_access_token(forged)


def test_refresh_token_hash_is_deterministic_and_opaque() -> None:
    service = _service()
    issued = service.issue_refresh_token(subject=uuid4())
    assert issued.raw_token != issued.token_hash
    assert service.hash_refresh_token(issued.raw_token) == issued.token_hash
    # Different raw tokens hash differently.
    other = service.issue_refresh_token(subject=uuid4())
    assert other.token_hash != issued.token_hash
