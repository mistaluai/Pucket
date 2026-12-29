from collections.abc import Callable
from datetime import datetime, timedelta, timezone
import hashlib
from uuid import uuid4

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.repositories.mock.auth_mock_repository import MockAuthRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork

UowFactory = Callable[[], UnitOfWorkProtocol]


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthRepositoryContractTests:
    """Storage-agnostic contract tests for AuthRepositoryProtocol + UnitOfWork.

    Subclasses provide a ``uow_factory`` fixture so the exact same suite runs
    against both Mock and PostgreSQL backends.
    """

    # --- Users CRUD & Normalization ---

    @pytest.mark.asyncio
    async def test_create_and_get_user_normalizes_email_and_handles_missing(
        self,
        uow_factory: UowFactory,
    ) -> None:
        created_at = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            created = await uow.auth.create_user(
                email="  Straße@Example.COM  ",
                password_hash="argon2-hash-value",
                full_name="Ada Lovelace",
                created_at=created_at,
            )
            minimal = await uow.auth.create_user(
                email="minimal@example.com",
                password_hash="argon2-hash-minimal",
                created_at=created_at,
            )

        assert created.email == "strasse@example.com"
        assert created.password_hash == "argon2-hash-value"
        assert created.full_name == "Ada Lovelace"
        assert created.created_at == created_at
        assert created.is_active is True
        assert minimal.full_name is None
        assert minimal.id != created.id

        async with uow_factory() as uow:
            by_id = await uow.auth.get_by_id(created.id)
            by_email_exact = await uow.auth.get_by_email("strasse@example.com")
            by_email_unnormalized = await uow.auth.get_by_email(
                "  STRASSE@EXAMPLE.COM "
            )
            missing_by_id = await uow.auth.get_by_id(uuid4())
            missing_by_email = await uow.auth.get_by_email("nobody@example.com")

        assert by_id == created
        assert by_email_exact == created
        assert by_email_unnormalized == created
        assert missing_by_id is None
        assert missing_by_email is None

    @pytest.mark.asyncio
    async def test_create_user_rejects_duplicate_normalized_email(
        self,
        uow_factory: UowFactory,
    ) -> None:
        async with uow_factory() as uow:
            await uow.auth.create_user(
                email="dup@example.com",
                password_hash="first-hash",
            )

        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.auth.create_user(
                    email="  DUP@Example.COM ",
                    password_hash="second-hash",
                )

    # --- Sessions CRUD, Uniqueness & Revocation ---

    @pytest.mark.asyncio
    async def test_create_and_get_session_and_reject_duplicate_token_hash(
        self,
        uow_factory: UowFactory,
    ) -> None:
        created_at = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        expires_at = created_at + timedelta(minutes=30)
        token_hash = _token_hash("contract-session-token")

        async with uow_factory() as uow:
            user = await uow.auth.create_user(
                email="session-owner@example.com",
                password_hash="hashed-password",
                created_at=created_at,
            )
            session = await uow.auth.create_session(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=expires_at,
                created_at=created_at,
            )

        assert session.user_id == user.id
        assert session.token_hash == token_hash
        assert session.created_at == created_at
        assert session.expires_at == expires_at
        assert session.revoked_at is None

        async with uow_factory() as uow:
            fetched = await uow.auth.get_by_token_hash(token_hash)
            missing = await uow.auth.get_by_token_hash(_token_hash("unknown-token"))

        assert fetched == session
        assert missing is None

        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.auth.create_session(
                    user_id=user.id,
                    token_hash=token_hash,
                    expires_at=expires_at + timedelta(minutes=30),
                    created_at=created_at,
                )

    @pytest.mark.asyncio
    async def test_revoke_session_is_idempotent_and_ignores_unknown_session(
        self,
        uow_factory: UowFactory,
    ) -> None:
        t_create = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        t_first_revoke = datetime(2026, 12, 10, 10, 5, tzinfo=timezone.utc)
        t_second_revoke = datetime(2026, 12, 10, 10, 15, tzinfo=timezone.utc)
        token_hash = _token_hash("revocable-token")

        async with uow_factory() as uow:
            user = await uow.auth.create_user(
                email="revoke-owner@example.com",
                password_hash="hashed-password",
                created_at=t_create,
            )
            session = await uow.auth.create_session(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=t_create + timedelta(hours=1),
                created_at=t_create,
            )

        async with uow_factory() as uow:
            # Unknown session_id is a safe no-op
            await uow.auth.revoke(uuid4(), revoked_at=t_first_revoke)
            await uow.auth.revoke(session.id, revoked_at=t_first_revoke)

        async with uow_factory() as uow:
            first_revoked = await uow.auth.get_by_token_hash(token_hash)
            # Second revoke must preserve the original revoked_at timestamp
            await uow.auth.revoke(session.id, revoked_at=t_second_revoke)

        async with uow_factory() as uow:
            second_revoked = await uow.auth.get_by_token_hash(token_hash)

        assert first_revoked is not None
        assert first_revoked.revoked_at == t_first_revoke
        assert second_revoked is not None
        assert second_revoked.revoked_at == t_first_revoke

    # --- UnitOfWork Transactional Rollback ---

    @pytest.mark.asyncio
    async def test_uow_rolls_back_user_and_session_writes_and_revocations_on_exception(
        self,
        uow_factory: UowFactory,
    ) -> None:
        t_base = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        base_token_hash = _token_hash("baseline-session-token")
        ephemeral_token_hash = _token_hash("ephemeral-session-token")

        # 1. Commit a baseline user + active session
        async with uow_factory() as uow:
            base_user = await uow.auth.create_user(
                email="baseline@example.com",
                password_hash="hashed-password",
                created_at=t_base,
            )
            base_session = await uow.auth.create_session(
                user_id=base_user.id,
                token_hash=base_token_hash,
                expires_at=t_base + timedelta(hours=1),
                created_at=t_base,
            )

        # 2. Perform new writes + revoke existing session, then abort transaction
        with pytest.raises(RuntimeError, match="abort auth transaction"):
            async with uow_factory() as uow:
                ephemeral_user = await uow.auth.create_user(
                    email="ephemeral@example.com",
                    password_hash="hashed-password",
                )
                await uow.auth.create_session(
                    user_id=ephemeral_user.id,
                    token_hash=ephemeral_token_hash,
                    expires_at=t_base + timedelta(hours=1),
                    created_at=t_base,
                )
                await uow.auth.revoke(
                    base_session.id,
                    revoked_at=t_base + timedelta(minutes=5),
                )
                raise RuntimeError("abort auth transaction")

        # 3. Verify fresh transaction sees untouched baseline and none of the aborted writes
        async with uow_factory() as uow:
            assert await uow.auth.get_by_email("ephemeral@example.com") is None
            assert await uow.auth.get_by_token_hash(ephemeral_token_hash) is None
            persisted_session = await uow.auth.get_by_token_hash(base_token_hash)

        assert persisted_session is not None
        assert persisted_session.revoked_at is None

    @pytest.mark.asyncio
    async def test_revoke_session_clamps_clock_skew_to_created_at(
        self,
        uow_factory: UowFactory,
    ) -> None:
        t_created = datetime(2026, 12, 10, 14, 0, tzinfo=timezone.utc)
        token_hash = _token_hash("clock-skew-session-token")
        async with uow_factory() as uow:
            user = await uow.auth.create_user(
                email="skew@example.com",
                password_hash="hashed-password",
                created_at=t_created,
            )
            session = await uow.auth.create_session(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=t_created + timedelta(hours=1),
                created_at=t_created,
            )
            await uow.auth.revoke(
                session.id, revoked_at=t_created - timedelta(seconds=5)
            )
            fetched = await uow.auth.get_by_token_hash(token_hash)

        assert fetched is not None
        assert fetched.revoked_at == t_created


class TestMockAuthRepositoryContract(AuthRepositoryContractTests):
    """Run the shared Auth repository contract suite against MockAuthRepository."""

    @pytest.fixture()
    def uow_factory(self) -> UowFactory:
        repo = MockAuthRepository()
        return lambda: MockUnitOfWork(auth=repo)
