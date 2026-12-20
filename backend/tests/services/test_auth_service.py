from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from app.repositories.mock.auth_mock_repository import (
    DuplicateUserError,
    MockAuthRepository,
)
from app.security.token_generator import TokenGenerator
from app.services.auth_service import AuthService
from app.services.errors import BadRequestError, ConflictError, UnauthorizedError
from app.interfaces.repositories.errors import DuplicateEntityError
from app.schemas.auth import MAX_PASSWORD_LENGTH

import asyncio
from concurrent.futures import ThreadPoolExecutor
import threading
import time


class FakeClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 17, tzinfo=timezone.utc)


class FakeHasher:
    def __init__(self) -> None:
        self.hash_calls = 0
        self.verify_calls = 0

    def hash(self, password: str) -> str:
        self.hash_calls += 1
        return f"hashed:{password}"

    def verify(self, password: str, password_hash: str) -> bool:
        self.verify_calls += 1
        return password_hash == f"hashed:{password}"


def _build_service():
    repository = MockAuthRepository()
    users = MagicMock(wraps=repository)
    sessions = MagicMock(wraps=repository)
    hasher = FakeHasher()
    service = AuthService(
        users=users,
        sessions=sessions,
        password_hasher=hasher,
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )
    return service, repository, users, sessions, hasher


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("not-an-email", "securepassword123"),
        ("   ", "securepassword123"),
        ("missing-dot@example", "securepassword123"),
        ("user@example.com", "short"),
        ("owner@pucket.dev", "123"),
    ],
)
async def test_register_rejects_invalid_input_before_repo_or_hashing(
    email: str, password: str
):
    service, _, users, _, hasher = _build_service()

    with pytest.raises(BadRequestError):
        await service.register(email=email, password=password, full_name=None)

    users.get_by_email.assert_not_called()
    users.create_user.assert_not_called()
    assert hasher.hash_calls == 0


@pytest.mark.asyncio
async def test_register_normalizes_full_name_and_keeps_password_untrimmed():
    service, repository, _, _, _ = _build_service()

    created = await service.register(
        email="  Direct@Example.COM ",
        password="  12345678  ",
        full_name="  Ziad Nasser  ",
    )
    blank_name = await service.register(
        email="blank@example.com",
        password="12345678",
        full_name="   ",
    )

    assert created.email == "direct@example.com"
    assert created.full_name == "Ziad Nasser"
    stored = repository.get_by_id(created.id)
    assert stored is not None
    assert stored.password_hash == "hashed:  12345678  "
    assert blank_name.full_name is None


@pytest.mark.asyncio
@pytest.mark.parametrize("blank_token", ["", "   ", "\t\n"])
async def test_resolve_token_and_get_me_reject_blank_tokens_without_repo_lookup(
    blank_token: str,
):
    service, _, _, sessions, _ = _build_service()

    with pytest.raises(UnauthorizedError, match="Invalid or expired token"):
        await service.resolve_token(blank_token)
    with pytest.raises(UnauthorizedError, match="Invalid or expired token"):
        await service.get_me(blank_token)

    sessions.get_by_token_hash.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "repo_error",
    [
        DuplicateEntityError("race@example.com"),
        DuplicateUserError("race@example.com"),
    ],
)
async def test_register_maps_duplicate_repository_error_to_conflict(
    repo_error: Exception,
):
    service, _, users, _, _ = _build_service()
    users.get_by_email.return_value = None
    users.create_user.side_effect = repo_error

    with pytest.raises(ConflictError, match="Email already registered"):
        await service.register(
            email="race@example.com",
            password="securepassword123",
            full_name=None,
        )


@pytest.mark.asyncio
async def test_register_does_not_mask_generic_value_error_as_conflict():
    service, _, users, _, _ = _build_service()
    users.get_by_email.return_value = None
    users.create_user.side_effect = ValueError("unexpected repo bug")

    with pytest.raises(ValueError, match="unexpected repo bug"):
        await service.register(
            email="bug@example.com",
            password="securepassword123",
            full_name=None,
        )


@pytest.mark.asyncio
async def test_register_and_login_accept_password_at_max_length():
    service, _, _, _, _ = _build_service()
    exact_max = "a" * MAX_PASSWORD_LENGTH

    created = await service.register(
        email="max@example.com",
        password=exact_max,
        full_name=None,
    )
    token = await service.login(email="max@example.com", password=exact_max)

    assert created.email == "max@example.com"
    assert token.token_type == "bearer"
    assert token.access_token


@pytest.mark.asyncio
async def test_register_and_login_reject_oversized_password_before_hashing():
    service, _, users, sessions, hasher = _build_service()
    oversized = "a" * (MAX_PASSWORD_LENGTH + 1)

    with pytest.raises(BadRequestError, match=str(MAX_PASSWORD_LENGTH)):
        await service.register(
            email="new@example.com",
            password=oversized,
            full_name=None,
        )
    with pytest.raises(BadRequestError, match=str(MAX_PASSWORD_LENGTH)):
        await service.login(email="owner@pucket.dev", password=oversized)

    users.get_by_email.assert_not_called()
    users.create_user.assert_not_called()
    sessions.create_session.assert_not_called()
    assert hasher.hash_calls == 0
    assert hasher.verify_calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_email", [None, 123, ["user@example.com"]])
async def test_login_rejects_non_string_email_before_repo_or_hashing(bad_email):
    service, _, users, sessions, hasher = _build_service()

    with pytest.raises(BadRequestError, match="Email"):
        await service.login(email=bad_email, password="securepassword123")

    users.get_by_email.assert_not_called()
    sessions.create_session.assert_not_called()
    assert hasher.hash_calls == 0
    assert hasher.verify_calls == 0


@pytest.mark.asyncio
async def test_dummy_password_hash_cache_persists_across_service_instances():
    repository = MockAuthRepository()
    shared_hasher = FakeHasher()
    service_one = AuthService(
        users=repository,
        sessions=repository,
        password_hasher=shared_hasher,
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )
    service_two = AuthService(
        users=repository,
        sessions=repository,
        password_hasher=shared_hasher,
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )

    with pytest.raises(UnauthorizedError):
        await service_one.login("missing1@example.com", "wrongpassword")
    with pytest.raises(UnauthorizedError):
        await service_two.login("missing2@example.com", "wrongpassword")

    assert shared_hasher.hash_calls == 1
    assert shared_hasher.verify_calls == 2


@pytest.mark.asyncio
async def test_password_hashing_respects_executor_concurrency_bound():
    lock = threading.Lock()
    active = 0
    peak_active = 0

    class SlowTrackingHasher:
        def hash(self, password: str) -> str:
            nonlocal active, peak_active
            with lock:
                active += 1
                peak_active = max(peak_active, active)
            try:
                time.sleep(0.05)
                return f"hashed:{password}"
            finally:
                with lock:
                    active -= 1

        def verify(self, password: str, password_hash: str) -> bool:
            return password_hash == f"hashed:{password}"

    repository = MockAuthRepository()
    with ThreadPoolExecutor(max_workers=2) as bounded_executor:
        service = AuthService(
            users=repository,
            sessions=repository,
            password_hasher=SlowTrackingHasher(),
            token_generator=TokenGenerator(),
            clock=FakeClock(),
            hasher_executor=bounded_executor,
        )
        await asyncio.gather(
            *(
                service.register(
                    email=f"user{i}@example.com",
                    password="securepassword123",
                    full_name=None,
                )
                for i in range(6)
            )
        )

    assert peak_active == 2
