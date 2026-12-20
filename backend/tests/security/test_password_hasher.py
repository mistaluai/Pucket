import hashlib

import pytest

from app.security.password_hasher import PasswordHasher


def test_hash_and_verify_round_trip():
    hasher = PasswordHasher()
    password_hash = hasher.hash("securepassword123")

    assert password_hash != "securepassword123"
    assert hasher.verify("securepassword123", password_hash) is True
    assert hasher.verify("wrongpassword", password_hash) is False


@pytest.mark.parametrize(
    "invalid_hash",
    [
        "",
        "not-a-valid-hash",
        hashlib.sha256(b"password123").hexdigest(),
        "$2b$12$abcdefghijklmnopqrstuuABCDEFGHIJKLMNOPQRSTUVWXYZ01234",
    ],
)
def test_verify_returns_false_for_unknown_hash_formats(invalid_hash: str):
    hasher = PasswordHasher()

    assert hasher.verify("password123", invalid_hash) is False
