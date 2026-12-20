from datetime import datetime, timedelta, timezone
import hashlib

import pytest

from app.repositories.mock.auth_mock_repository import (
    DuplicateUserError,
    MockAuthRepository,
    SEED_OWNER_ID,
)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def test_seeded_users_are_available_after_initialization():
    repository = MockAuthRepository()

    user = repository.get_by_id(SEED_OWNER_ID)

    assert user is not None
    assert user.email == "owner@pucket.dev"
    assert user.password_hash != "password123"


def test_create_user_normalizes_email():
    repository = MockAuthRepository()

    user = repository.create_user(
        email="  NewUser@Example.COM ",
        password_hash="hashed-password",
        full_name="New User",
    )

    assert user.email == "newuser@example.com"
    assert repository.get_by_email("NEWUSER@EXAMPLE.COM") == user


def test_create_user_rejects_duplicate_normalized_email():
    repository = MockAuthRepository()
    repository.create_user(
        email="duplicate@example.com",
        password_hash="hashed-password",
    )

    with pytest.raises(DuplicateUserError):
        repository.create_user(
            email=" DUPLICATE@EXAMPLE.COM ",
            password_hash="another-hash",
        )


def test_session_lookup_uses_token_hash_and_does_not_store_raw_token():
    repository = MockAuthRepository()
    token = "opaque-access-token"
    token_hash = _token_hash(token)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)

    session = repository.create_session(SEED_OWNER_ID, token_hash, expires_at)

    assert repository.get_by_token_hash(token_hash) == session
    assert token not in repository._sessions_by_token_hash


def test_revoke_marks_session_revoked():
    repository = MockAuthRepository()
    session = repository.create_session(
        SEED_OWNER_ID,
        _token_hash("revoke-me"),
        datetime.now(timezone.utc) + timedelta(minutes=30),
    )

    repository.revoke(session.id)

    revoked = repository.get_by_token_hash(session.token_hash)
    assert revoked is not None
    assert revoked.revoked_at is not None


def test_compatibility_token_lookup_rejects_expired_session():
    repository = MockAuthRepository()
    token = "expired-token"
    repository.create_session(
        SEED_OWNER_ID,
        _token_hash(token),
        datetime.now(timezone.utc) - timedelta(seconds=1),
    )

    assert repository.get_user_by_token(token) is None


def test_reset_removes_users_and_sessions_created_during_test():
    repository = MockAuthRepository()
    user = repository.create_user(
        email="temporary@example.com",
        password_hash="hashed-password",
    )
    repository.create_session(
        user.id,
        _token_hash("temporary-token"),
        datetime.now(timezone.utc) + timedelta(minutes=30),
    )

    repository.reset()

    assert repository.get_by_email("temporary@example.com") is None
    assert repository.get_by_token_hash(_token_hash("temporary-token")) is None
    assert repository.get_by_id(SEED_OWNER_ID) is not None
