import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import threading
import time
from unittest.mock import AsyncMock

import pytest

from app.core.dependencies import (
    get_auth_repository,
    get_auth_service,
    get_unit_of_work,
)
from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.constants import MAX_EMAIL_LENGTH, MAX_FULL_NAME_LENGTH
from app.repositories.mock.auth_mock_repository import (
    DuplicateUserError,
    MockAuthRepository,
)
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.auth import MAX_PASSWORD_LENGTH
from app.security.token_generator import TokenGenerator
from app.services.auth_service import AuthService
from app.services.errors import BadRequestError, ConflictError, UnauthorizedError
from app.core.config import Settings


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


def _build_service() -> tuple[AuthService, MockAuthRepository, FakeHasher]:
    repository = MockAuthRepository()
    hasher = FakeHasher()
    service = AuthService(
        uow=MockUnitOfWork(auth=repository),
        password_hasher=hasher,
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )
    return service, repository, hasher


def test_dependency_injection_wires_per_request_uow_and_shared_security_singletons():
    repo = get_auth_repository()
    uow_a = get_unit_of_work()
    uow_b = get_unit_of_work()
    settings = Settings(access_token_ttl_minutes=45)
    svc_a = get_auth_service(uow=uow_a, settings=settings)
    svc_b = get_auth_service(uow=uow_b, settings=settings)

    assert isinstance(svc_a, AuthService)
    assert isinstance(svc_b, AuthService)
    assert uow_a is not uow_b
    assert svc_a._uow is uow_a
    assert svc_b._uow is uow_b
    assert svc_a._uow.auth is repo
    assert svc_b._uow.auth is repo
    assert svc_a._password_hasher is svc_b._password_hasher
    assert svc_a._token_generator is svc_b._token_generator
    assert svc_a._clock is svc_b._clock
    assert svc_a._access_token_ttl == timedelta(minutes=45)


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
    monkeypatch: pytest.MonkeyPatch,
    email: str,
    password: str,
):
    service, repository, hasher = _build_service()
    get_by_email_spy = AsyncMock(wraps=repository.get_by_email)
    create_user_spy = AsyncMock(wraps=repository.create_user)
    monkeypatch.setattr(repository, "get_by_email", get_by_email_spy)
    monkeypatch.setattr(repository, "create_user", create_user_spy)

    with pytest.raises(BadRequestError):
        await service.register(email=email, password=password, full_name=None)

    get_by_email_spy.assert_not_awaited()
    create_user_spy.assert_not_awaited()
    assert hasher.hash_calls == 0


@pytest.mark.asyncio
async def test_register_normalizes_full_name_and_keeps_password_untrimmed():
    service, repository, _ = _build_service()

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
    assert created.created_at == FakeClock().now()
    stored = await repository.get_by_id(created.id)
    assert stored is not None
    assert stored.password_hash == "hashed:  12345678  "
    assert blank_name.full_name is None


@pytest.mark.asyncio
@pytest.mark.parametrize("blank_token", ["", "   ", "\t\n"])
async def test_resolve_token_and_get_me_reject_blank_tokens_without_repo_lookup(
    monkeypatch: pytest.MonkeyPatch,
    blank_token: str,
):
    service, repository, _ = _build_service()
    get_by_token_hash_spy = AsyncMock(wraps=repository.get_by_token_hash)
    monkeypatch.setattr(repository, "get_by_token_hash", get_by_token_hash_spy)

    with pytest.raises(UnauthorizedError, match="Invalid or expired token"):
        await service.resolve_token(blank_token)
    with pytest.raises(UnauthorizedError, match="Invalid or expired token"):
        await service.get_me(blank_token)

    get_by_token_hash_spy.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "repo_error",
    [
        DuplicateEntityError("race@example.com"),
        DuplicateUserError("race@example.com"),
    ],
)
async def test_register_maps_duplicate_repository_error_to_conflict(
    monkeypatch: pytest.MonkeyPatch,
    repo_error: Exception,
):
    service, repository, _ = _build_service()
    monkeypatch.setattr(repository, "get_by_email", AsyncMock(return_value=None))
    monkeypatch.setattr(repository, "create_user", AsyncMock(side_effect=repo_error))

    with pytest.raises(ConflictError, match="Email already registered"):
        await service.register(
            email="race@example.com",
            password="securepassword123",
            full_name=None,
        )


@pytest.mark.asyncio
async def test_register_does_not_mask_generic_value_error_as_conflict(
    monkeypatch: pytest.MonkeyPatch,
):
    service, repository, _ = _build_service()
    monkeypatch.setattr(repository, "get_by_email", AsyncMock(return_value=None))
    monkeypatch.setattr(
        repository,
        "create_user",
        AsyncMock(side_effect=ValueError("unexpected repo bug")),
    )

    with pytest.raises(ValueError, match="unexpected repo bug"):
        await service.register(
            email="bug@example.com",
            password="securepassword123",
            full_name=None,
        )


@pytest.mark.asyncio
async def test_register_and_login_accept_password_at_max_length():
    service, _, _ = _build_service()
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
async def test_register_and_login_reject_oversized_password_before_hashing(
    monkeypatch: pytest.MonkeyPatch,
):
    service, repository, hasher = _build_service()
    get_by_email_spy = AsyncMock(wraps=repository.get_by_email)
    create_user_spy = AsyncMock(wraps=repository.create_user)
    create_session_spy = AsyncMock(wraps=repository.create_session)
    monkeypatch.setattr(repository, "get_by_email", get_by_email_spy)
    monkeypatch.setattr(repository, "create_user", create_user_spy)
    monkeypatch.setattr(repository, "create_session", create_session_spy)
    oversized = "a" * (MAX_PASSWORD_LENGTH + 1)

    with pytest.raises(BadRequestError, match=str(MAX_PASSWORD_LENGTH)):
        await service.register(
            email="new@example.com",
            password=oversized,
            full_name=None,
        )
    with pytest.raises(BadRequestError, match=str(MAX_PASSWORD_LENGTH)):
        await service.login(email="owner@pucket.dev", password=oversized)

    get_by_email_spy.assert_not_awaited()
    create_user_spy.assert_not_awaited()
    create_session_spy.assert_not_awaited()
    assert hasher.hash_calls == 0
    assert hasher.verify_calls == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_email", [None, 123, ["user@example.com"]])
async def test_login_rejects_non_string_email_before_repo_or_hashing(
    monkeypatch: pytest.MonkeyPatch,
    bad_email,
):
    service, repository, hasher = _build_service()
    get_by_email_spy = AsyncMock(wraps=repository.get_by_email)
    create_session_spy = AsyncMock(wraps=repository.create_session)
    monkeypatch.setattr(repository, "get_by_email", get_by_email_spy)
    monkeypatch.setattr(repository, "create_session", create_session_spy)

    with pytest.raises(BadRequestError, match="Email"):
        await service.login(email=bad_email, password="securepassword123")

    get_by_email_spy.assert_not_awaited()
    create_session_spy.assert_not_awaited()
    assert hasher.hash_calls == 0
    assert hasher.verify_calls == 0


@pytest.mark.asyncio
async def test_dummy_password_hash_cache_persists_across_service_instances():
    repository = MockAuthRepository()
    shared_hasher = FakeHasher()
    service_one = AuthService(
        uow=MockUnitOfWork(auth=repository),
        password_hasher=shared_hasher,
        token_generator=TokenGenerator(),
        clock=FakeClock(),
    )
    service_two = AuthService(
        uow=MockUnitOfWork(auth=repository),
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
    hasher = SlowTrackingHasher()
    token_generator = TokenGenerator()
    clock = FakeClock()

    with ThreadPoolExecutor(max_workers=2) as bounded_executor:

        def _make_request_service() -> AuthService:
            return AuthService(
                uow=MockUnitOfWork(auth=repository),
                password_hasher=hasher,
                token_generator=token_generator,
                clock=clock,
                hasher_executor=bounded_executor,
            )

        await asyncio.gather(
            *(
                _make_request_service().register(
                    email=f"user{i}@example.com",
                    password="securepassword123",
                    full_name=None,
                )
                for i in range(6)
            )
        )

    assert peak_active == 2


@pytest.mark.asyncio
async def test_register_rejects_oversized_email_and_full_name():
    service, _, hasher = _build_service()
    oversized_email = f"{'a' * MAX_EMAIL_LENGTH}@example.com"
    oversized_name = "n" * (MAX_FULL_NAME_LENGTH + 1)

    with pytest.raises(BadRequestError, match=str(MAX_EMAIL_LENGTH)):
        await service.register(
            email=oversized_email,
            password="securepassword123",
            full_name=None,
        )
    with pytest.raises(BadRequestError, match=str(MAX_EMAIL_LENGTH)):
        await service.login(
            email=oversized_email,
            password="securepassword123",
        )
    with pytest.raises(BadRequestError, match=str(MAX_FULL_NAME_LENGTH)):
        await service.register(
            email="ok@example.com",
            password="securepassword123",
            full_name=oversized_name,
        )

    assert hasher.hash_calls == 0
    assert hasher.verify_calls == 0


@pytest.mark.asyncio
async def test_logout_revokes_active_session_and_rejects_invalid_tokens():
    service, _, _ = _build_service()
    await service.register("logout-user@example.com", "securepassword123", "User")
    token = (
        await service.login("logout-user@example.com", "securepassword123")
    ).access_token

    result = await service.logout(token)
    assert result.status == "logged_out"

    with pytest.raises(UnauthorizedError):
        await service.resolve_token(token)
    with pytest.raises(UnauthorizedError):
        await service.logout(token)
    with pytest.raises(UnauthorizedError):
        await service.logout("   ")
