from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.repositories.mock.api_key_mock_repository import MockApiKeyRepository
from app.repositories.mock.project_mock_repository import (
    MockProjectRepository,
    SEED_PROJECT_ID,
)
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.security.token_generator import hash_token

UowFactory = Callable[[], UnitOfWorkProtocol]


class ApiKeyRepositoryContractTests:
    """Storage-agnostic contract tests for ApiKeyRepositoryProtocol + UnitOfWork."""

    @pytest.fixture()
    def project_id(self) -> UUID:
        return SEED_PROJECT_ID

    @pytest.fixture()
    def other_project_id(self) -> UUID:
        return uuid4()

    @pytest.fixture()
    def creator_id(self) -> UUID:
        return SEED_OWNER_ID

    @pytest.mark.asyncio
    async def test_create_get_and_project_scoping(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
        creator_id: UUID,
    ) -> None:
        created_at = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)
        key_hash = hash_token(f"pck_key_{uuid4().hex}")

        async with uow_factory() as uow:
            created = await uow.api_keys.create_api_key(
                project_id=project_id,
                name="  prod-sdk  ",
                key_prefix="pck_key_abcd",
                key_hash=key_hash,
                created_by=creator_id,
                created_at=created_at,
            )

        assert created.name == "prod-sdk"
        assert created.project_id == project_id
        assert created.key_prefix == "pck_key_abcd"
        assert created.key_hash == key_hash
        assert created.created_by == creator_id
        assert created.created_at == created_at
        assert created.last_used_at is None
        assert created.revoked_at is None

        async with uow_factory() as uow:
            assert await uow.api_keys.get_by_id(project_id, created.id) == created
            assert await uow.api_keys.get_by_id(other_project_id, created.id) is None
            assert await uow.api_keys.get_by_key_hash(key_hash) == created
            assert await uow.api_keys.get_by_key_hash("nonexistent") is None

    @pytest.mark.asyncio
    async def test_duplicate_active_name_and_hash_constraints_and_reuse_after_revoke(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
        creator_id: UUID,
    ) -> None:
        base_time = datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc)
        hash_one = hash_token(f"pck_key_{uuid4().hex}")
        hash_two = hash_token(f"pck_key_{uuid4().hex}")
        hash_three = hash_token(f"pck_key_{uuid4().hex}")

        async with uow_factory() as uow:
            first = await uow.api_keys.create_api_key(
                project_id=project_id,
                name="ci-key",
                key_prefix="pck_key_0001",
                key_hash=hash_one,
                created_by=creator_id,
                created_at=base_time,
            )
            with pytest.raises(DuplicateEntityError):
                await uow.api_keys.create_api_key(
                    project_id=project_id,
                    name="ci-key",
                    key_prefix="pck_key_0002",
                    key_hash=hash_two,
                    created_by=creator_id,
                    created_at=base_time + timedelta(seconds=1),
                )
            with pytest.raises(DuplicateEntityError):
                await uow.api_keys.create_api_key(
                    project_id=other_project_id,
                    name="other-name",
                    key_prefix="pck_key_0003",
                    key_hash=hash_one,
                    created_by=creator_id,
                    created_at=base_time + timedelta(seconds=2),
                )
            # Same name in a different project is allowed
            other = await uow.api_keys.create_api_key(
                project_id=other_project_id,
                name="ci-key",
                key_prefix="pck_key_0004",
                key_hash=hash_two,
                created_by=creator_id,
                created_at=base_time + timedelta(seconds=3),
            )
            assert other.project_id == other_project_id

        # Revoking frees the active name within the project
        revoked_at = base_time + timedelta(minutes=5)
        async with uow_factory() as uow:
            revoked = await uow.api_keys.revoke(
                project_id, first.id, revoked_at=revoked_at
            )
            assert revoked is not None
            assert revoked.revoked_at == revoked_at
            # Idempotent: preserves original revoked_at
            revoked_again = await uow.api_keys.revoke(
                project_id, first.id, revoked_at=revoked_at + timedelta(minutes=5)
            )
            assert revoked_again is not None
            assert revoked_again.revoked_at == revoked_at

            replacement = await uow.api_keys.create_api_key(
                project_id=project_id,
                name="ci-key",
                key_prefix="pck_key_0005",
                key_hash=hash_three,
                created_by=creator_id,
                created_at=revoked_at + timedelta(seconds=1),
            )
            assert replacement.id != first.id

    @pytest.mark.asyncio
    async def test_list_cursor_pagination_desc_and_include_revoked(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        creator_id: UUID,
    ) -> None:
        base_time = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
        created_ids: list[UUID] = []

        async with uow_factory() as uow:
            for idx in range(4):
                record = await uow.api_keys.create_api_key(
                    project_id=project_id,
                    name=f"key-{idx}",
                    key_prefix=f"pck_key_000{idx}",
                    key_hash=hash_token(f"pck_key_{uuid4().hex}"),
                    created_by=creator_id,
                    created_at=base_time + timedelta(seconds=idx),
                )
                created_ids.append(record.id)
            await uow.api_keys.revoke(
                project_id, created_ids[1], revoked_at=base_time + timedelta(minutes=1)
            )

        async with uow_factory() as uow:
            page1, cursor1 = await uow.api_keys.list_api_keys(
                project_id, include_revoked=False, limit=2
            )
            assert [k.id for k in page1] == [created_ids[3], created_ids[2]]
            assert cursor1 is not None

            page2, cursor2 = await uow.api_keys.list_api_keys(
                project_id, include_revoked=False, cursor=cursor1, limit=2
            )
            assert [k.id for k in page2] == [created_ids[0]]
            assert cursor2 is None

            all_keys, all_cursor = await uow.api_keys.list_api_keys(
                project_id, include_revoked=True, limit=10
            )
            assert [k.id for k in all_keys] == list(reversed(created_ids))
            assert all_cursor is None

    @pytest.mark.asyncio
    async def test_touch_last_used_debounces_and_skips_revoked(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        creator_id: UUID,
    ) -> None:
        t0 = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
        async with uow_factory() as uow:
            created = await uow.api_keys.create_api_key(
                project_id=project_id,
                name="sdk-touch",
                key_prefix="pck_key_t001",
                key_hash=hash_token(f"pck_key_{uuid4().hex}"),
                created_by=creator_id,
                created_at=t0,
            )

        async with uow_factory() as uow:
            assert (
                await uow.api_keys.touch_last_used(
                    created.id, used_at=t0 + timedelta(seconds=10)
                )
                is True
            )
            # Within 300s debounce window -> skipped
            assert (
                await uow.api_keys.touch_last_used(
                    created.id, used_at=t0 + timedelta(seconds=60)
                )
                is False
            )
            # After debounce window -> updated
            assert (
                await uow.api_keys.touch_last_used(
                    created.id, used_at=t0 + timedelta(seconds=310)
                )
                is True
            )

        async with uow_factory() as uow:
            fetched = await uow.api_keys.get_by_id(project_id, created.id)
            assert fetched is not None
            assert fetched.last_used_at == t0 + timedelta(seconds=310)
            await uow.api_keys.revoke(
                project_id, created.id, revoked_at=t0 + timedelta(seconds=400)
            )
            assert (
                await uow.api_keys.touch_last_used(
                    created.id, used_at=t0 + timedelta(seconds=1000)
                )
                is False
            )

    @pytest.mark.asyncio
    async def test_uow_rollback_discards_created_api_key(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        creator_id: UUID,
    ) -> None:
        key_hash = hash_token(f"pck_key_{uuid4().hex}")
        with pytest.raises(RuntimeError, match="boom"):
            async with uow_factory() as uow:
                await uow.api_keys.create_api_key(
                    project_id=project_id,
                    name="rollback-key",
                    key_prefix="pck_key_rb01",
                    key_hash=key_hash,
                    created_by=creator_id,
                )
                raise RuntimeError("boom")

        async with uow_factory() as uow:
            assert await uow.api_keys.get_by_key_hash(key_hash) is None

    @pytest.mark.asyncio
    async def test_revoke_clamps_clock_skew_and_deleted_project_invalidates_key(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        creator_id: UUID,
    ) -> None:
        created_at = datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)
        key_hash = hash_token(f"pck_key_{uuid4().hex}")
        async with uow_factory() as uow:
            created = await uow.api_keys.create_api_key(
                project_id=project_id,
                name="skew-key",
                key_prefix="pck_key_sk01",
                key_hash=key_hash,
                created_by=creator_id,
                created_at=created_at,
            )
            assert await uow.api_keys.get_by_key_hash(key_hash) is not None
            # Revoking with an earlier timestamp must clamp to created_at
            revoked = await uow.api_keys.revoke(
                project_id, created.id, revoked_at=created_at - timedelta(minutes=5)
            )
            assert revoked is not None
            assert revoked.revoked_at == created_at

        active_hash = hash_token(f"pck_key_{uuid4().hex}")
        async with uow_factory() as uow:
            await uow.api_keys.create_api_key(
                project_id=project_id,
                name="live-before-delete",
                key_prefix="pck_key_dl01",
                key_hash=active_hash,
                created_by=creator_id,
                created_at=created_at,
            )
            assert await uow.api_keys.get_by_key_hash(active_hash) is not None
            assert await uow.projects.delete_project(project_id) is True

        async with uow_factory() as uow:
            assert await uow.api_keys.get_by_key_hash(active_hash) is None


class TestMockApiKeyRepositoryContract(ApiKeyRepositoryContractTests):
    @pytest.fixture()
    def uow_factory(self) -> UowFactory:
        projects = MockProjectRepository()
        api_keys = MockApiKeyRepository(project_repository=projects)
        return lambda: MockUnitOfWork(api_keys=api_keys, projects=projects)
