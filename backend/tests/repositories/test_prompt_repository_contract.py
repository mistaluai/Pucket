from collections.abc import Callable
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork

UowFactory = Callable[[], UnitOfWorkProtocol]


class PromptRepositoryContractTests:
    """Storage-agnostic contract tests for PromptRepositoryProtocol + UnitOfWork.

    Subclasses provide ``uow_factory``, ``project_id``, and ``other_project_id``
    fixtures so the exact same suite runs against both Mock and PostgreSQL backends.
    """

    @pytest.fixture()
    def actor_id(self) -> UUID:
        return uuid4()

    # --- Prompts CRUD, Scoping & Ordering ---

    @pytest.mark.asyncio
    async def test_create_and_get_prompt_with_project_isolation(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        created_at = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            created = await uow.prompts.create_prompt(
                project_id=project_id,
                name="welcome-email",
                created_at=created_at,
            )

        assert created.project_id == project_id
        assert created.name == "welcome-email"
        assert created.archived is False
        assert created.archived_at is None
        assert created.latest_version == 0
        assert created.created_at == created_at
        assert created.updated_at == created_at

        async with uow_factory() as uow:
            fetched = await uow.prompts.get_prompt(project_id, "welcome-email")
            cross_tenant = await uow.prompts.get_prompt(
                other_project_id, "welcome-email"
            )
            missing = await uow.prompts.get_prompt(project_id, "does-not-exist")
            other_created = await uow.prompts.create_prompt(
                project_id=other_project_id,
                name="welcome-email",
                created_at=created_at,
            )

        assert fetched == created
        assert cross_tenant is None
        assert missing is None
        assert other_created.project_id == other_project_id
        assert other_created.id != created.id

    @pytest.mark.asyncio
    async def test_create_prompt_rejects_duplicate_name_including_archived(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        ts = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "active-prompt", created_at=ts)
            await uow.prompts.create_prompt(
                project_id,
                "archived-prompt",
                created_at=ts,
                archived=True,
                archived_at=ts,
            )

        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.prompts.create_prompt(project_id, "active-prompt")

        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.prompts.create_prompt(project_id, "archived-prompt")

    @pytest.mark.asyncio
    async def test_list_prompts_deterministic_order_pagination_and_archive_filter(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
        t4 = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            # Insert out of order, including identical created_at timestamps for tie-breaking
            await uow.prompts.create_prompt(project_id, "alpha", created_at=t1)
            await uow.prompts.create_prompt(project_id, "beta", created_at=t2)
            await uow.prompts.create_prompt(project_id, "aardvark", created_at=t2)
            await uow.prompts.create_prompt(project_id, "zebra", created_at=t3)
            await uow.prompts.create_prompt(
                project_id,
                "archived-newest",
                created_at=t4,
                archived=True,
                archived_at=t4,
            )
            await uow.prompts.create_prompt(
                other_project_id, "foreign-prompt", created_at=t4
            )

        async with uow_factory() as uow:
            active, active_total = await uow.prompts.list_prompts(
                project_id, page=1, page_size=10, include_archived=False
            )
            all_items, all_total = await uow.prompts.list_prompts(
                project_id, page=1, page_size=10, include_archived=True
            )
            page1, p1_total = await uow.prompts.list_prompts(
                project_id, page=1, page_size=2, include_archived=False
            )
            page2, p2_total = await uow.prompts.list_prompts(
                project_id, page=2, page_size=2, include_archived=False
            )
            beyond, beyond_total = await uow.prompts.list_prompts(
                project_id, page=5, page_size=2, include_archived=False
            )

        assert active_total == 4
        assert [p.name for p in active] == ["zebra", "aardvark", "beta", "alpha"]
        assert all_total == 5
        assert [p.name for p in all_items] == [
            "archived-newest",
            "zebra",
            "aardvark",
            "beta",
            "alpha",
        ]
        assert p1_total == 4 and [p.name for p in page1] == ["zebra", "aardvark"]
        assert p2_total == 4 and [p.name for p in page2] == ["beta", "alpha"]
        assert beyond_total == 4 and beyond == []

    @pytest.mark.asyncio
    async def test_archive_prompt_is_idempotent_and_preserves_versions(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
        actor_id: UUID,
    ) -> None:
        t_create = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
        t_first_archive = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
        t_second_archive = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
        async with uow_factory() as uow:
            await uow.prompts.create_prompt(
                project_id, "legacy-prompt", created_at=t_create
            )
            await uow.prompts.create_prompt_version(
                project_id=project_id,
                prompt_name="legacy-prompt",
                template="Hello {{name}}",
                created_by=actor_id,
                created_by_type="user",
                created_at=t_create,
            )

        async with uow_factory() as uow:
            missing = await uow.prompts.archive_prompt(project_id, "missing")
            cross_tenant = await uow.prompts.archive_prompt(
                other_project_id, "legacy-prompt", archived_at=t_first_archive
            )
            first = await uow.prompts.archive_prompt(
                project_id, "legacy-prompt", archived_at=t_first_archive
            )

        assert missing is None
        assert cross_tenant is None
        assert first is not None
        assert first.archived is True
        assert first.archived_at == t_first_archive
        assert first.updated_at == t_first_archive

        async with uow_factory() as uow:
            second = await uow.prompts.archive_prompt(
                project_id, "legacy-prompt", archived_at=t_second_archive
            )
            versions, total = await uow.prompts.list_prompt_versions(
                project_id, "legacy-prompt"
            )

        assert second is not None
        assert second.archived is True
        assert second.archived_at == t_first_archive
        assert second.updated_at == t_first_archive
        assert total == 1
        assert versions[0].version_number == 1

    # --- Versions CRUD, Immutability, Scoping & Ordering ---

    @pytest.mark.asyncio
    async def test_versions_increment_preserve_attribution_and_are_immutable(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
        actor_id: UUID,
    ) -> None:
        t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
        custom_v1_id = uuid4()
        caller_config = {"model": "gpt-4.1", "nested": {"temp": 0.3}}

        async with uow_factory() as uow:
            parent = await uow.prompts.create_prompt(
                project_id, "versioned-prompt", created_at=t1
            )
            assert (
                await uow.prompts.get_latest_prompt_version(
                    project_id, "versioned-prompt"
                )
                is None
            )

            v1 = await uow.prompts.create_prompt_version(
                project_id=project_id,
                prompt_name="versioned-prompt",
                template="v1 template",
                config=caller_config,
                change_summary="Initial",
                created_by=actor_id,
                created_by_type="user",
                created_at=t1,
                version_id=custom_v1_id,
            )
            # Mutating caller dict must not affect stored snapshot
            caller_config["nested"]["temp"] = 9.9

            v2 = await uow.prompts.create_prompt_version(
                project_id=project_id,
                prompt_name="versioned-prompt",
                template="v2 template",
                config=None,
                change_summary=None,
                created_by=None,
                created_by_type=None,
                created_at=t2,
            )
            v3 = await uow.prompts.create_prompt_version(
                project_id=project_id,
                prompt_name="versioned-prompt",
                template="v3 template",
                config={"model": "gpt-4.1-mini"},
                change_summary="Third",
                created_by=actor_id,
                created_by_type="user",
                created_at=t3,
            )

        assert v1.id == custom_v1_id
        assert v1.prompt_id == parent.id
        assert v1.version_number == 1
        assert v1.created_by == actor_id
        assert v1.created_by_type == "user"
        assert v2.version_number == 2
        assert v2.config == {}
        assert v2.created_by is None and v2.created_by_type is None
        assert v3.version_number == 3
        assert v3.created_by_type == "user"

        async with uow_factory() as uow:
            updated_parent = await uow.prompts.get_prompt(
                project_id, "versioned-prompt"
            )
            fetched_v1 = await uow.prompts.get_prompt_version(
                project_id, "versioned-prompt", 1
            )
            by_id = await uow.prompts.get_prompt_version_by_id(project_id, custom_v1_id)
            cross_tenant_by_id = await uow.prompts.get_prompt_version_by_id(
                other_project_id, custom_v1_id
            )
            latest = await uow.prompts.get_latest_prompt_version(
                project_id, "versioned-prompt"
            )
            page1, total1 = await uow.prompts.list_prompt_versions(
                project_id, "versioned-prompt", page=1, page_size=2
            )
            page2, total2 = await uow.prompts.list_prompt_versions(
                project_id, "versioned-prompt", page=2, page_size=2
            )

        assert updated_parent is not None
        assert updated_parent.latest_version == 3
        assert updated_parent.updated_at == t3

        assert fetched_v1 is not None
        assert fetched_v1.config == {"model": "gpt-4.1", "nested": {"temp": 0.3}}
        # Mutating returned config must not leak into subsequent reads
        fetched_v1.config["nested"]["temp"] = -1.0

        async with uow_factory() as uow:
            refetched_v1 = await uow.prompts.get_prompt_version(
                project_id, "versioned-prompt", 1
            )

        assert refetched_v1 is not None
        assert refetched_v1.config == {"model": "gpt-4.1", "nested": {"temp": 0.3}}

        assert by_id == refetched_v1
        assert cross_tenant_by_id is None
        assert latest is not None and latest.version_number == 3
        assert total1 == 3 and [v.version_number for v in page1] == [3, 2]
        assert total2 == 3 and [v.version_number for v in page2] == [1]

    @pytest.mark.asyncio
    async def test_version_operations_handle_missing_prompts_and_versions(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        with pytest.raises(KeyError):
            async with uow_factory() as uow:
                await uow.prompts.create_prompt_version(
                    project_id=project_id,
                    prompt_name="missing-prompt",
                    template="Hello",
                )

        async with uow_factory() as uow:
            assert (
                await uow.prompts.get_prompt_version(project_id, "missing-prompt", 1)
                is None
            )
            assert (
                await uow.prompts.get_prompt_version_by_id(project_id, uuid4()) is None
            )
            assert (
                await uow.prompts.get_latest_prompt_version(
                    project_id, "missing-prompt"
                )
                is None
            )
            assert await uow.prompts.list_prompt_versions(
                project_id, "missing-prompt"
            ) == ([], 0)

    # --- Labels (Atomic Upsert, Single Lookup, Batching, Delete) ---

    @pytest.mark.asyncio
    async def test_label_lifecycle_atomic_upsert_single_lookup_and_delete(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "labeled-prompt")
            await uow.prompts.create_prompt_version(
                project_id, "labeled-prompt", template="v1"
            )
            await uow.prompts.create_prompt_version(
                project_id, "labeled-prompt", template="v2"
            )

        with pytest.raises(KeyError):
            async with uow_factory() as uow:
                await uow.prompts.upsert_label(
                    project_id, "missing-prompt", "production", 1
                )

        async with uow_factory() as uow:
            created = await uow.prompts.upsert_label(
                project_id, "labeled-prompt", "production", 1
            )
            updated = await uow.prompts.upsert_label(
                project_id, "labeled-prompt", "production", 2
            )
            created_staging = await uow.prompts.upsert_label(
                project_id, "labeled-prompt", "staging", 1
            )

        assert created is True
        assert updated is False
        assert created_staging is True

        async with uow_factory() as uow:
            assert (
                await uow.prompts.get_label_version(
                    project_id, "labeled-prompt", "production"
                )
                == 2
            )
            assert (
                await uow.prompts.get_label_version(
                    project_id, "labeled-prompt", "missing"
                )
                is None
            )
            assert (
                await uow.prompts.get_label_version(
                    other_project_id, "labeled-prompt", "production"
                )
                is None
            )
            assert await uow.prompts.get_labels_for_prompt(
                project_id, "labeled-prompt"
            ) == {"production": 2, "staging": 1}

            deleted_first = await uow.prompts.delete_label(
                project_id, "labeled-prompt", "staging"
            )
            deleted_again = await uow.prompts.delete_label(
                project_id, "labeled-prompt", "staging"
            )
            deleted_missing_prompt = await uow.prompts.delete_label(
                project_id, "missing-prompt", "production"
            )

        assert deleted_first is True
        assert deleted_again is False
        assert deleted_missing_prompt is False

        async with uow_factory() as uow:
            assert await uow.prompts.get_labels_for_prompt(
                project_id, "labeled-prompt"
            ) == {"production": 2}

    @pytest.mark.asyncio
    async def test_get_labels_for_prompts_batches_and_enforces_project_scope(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
    ) -> None:
        async with uow_factory() as uow:
            p1 = await uow.prompts.create_prompt(project_id, "prompt-one")
            await uow.prompts.create_prompt_version(project_id, "prompt-one", "v1")
            await uow.prompts.upsert_label(project_id, "prompt-one", "production", 1)

            p2 = await uow.prompts.create_prompt(project_id, "prompt-two")
            await uow.prompts.create_prompt_version(project_id, "prompt-two", "v1")
            await uow.prompts.create_prompt_version(project_id, "prompt-two", "v2")
            await uow.prompts.upsert_label(project_id, "prompt-two", "staging", 2)

            p_unlabeled = await uow.prompts.create_prompt(project_id, "unlabeled")
            await uow.prompts.create_prompt_version(project_id, "unlabeled", "v1")

            p_foreign = await uow.prompts.create_prompt(
                other_project_id, "foreign-prompt"
            )
            await uow.prompts.create_prompt_version(
                other_project_id, "foreign-prompt", "v1"
            )
            await uow.prompts.upsert_label(
                other_project_id, "foreign-prompt", "production", 1
            )

        async with uow_factory() as uow:
            empty_result = await uow.prompts.get_labels_for_prompts(project_id, [])
            batched = await uow.prompts.get_labels_for_prompts(
                project_id,
                [p1.id, p2.id, p_unlabeled.id, p_foreign.id, uuid4()],
            )

        assert empty_result == {}
        assert batched == {
            p1.id: {"production": 1},
            p2.id: {"staging": 2},
        }
        assert batched.get(p_unlabeled.id, {}) == {}
        assert p_foreign.id not in batched

    # --- UnitOfWork Transactional Rollback ---

    @pytest.mark.asyncio
    async def test_uow_rolls_back_partial_writes_and_mutations_on_exception(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        # 1. Seed a committed baseline prompt with v1 and a label
        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "baseline")
            await uow.prompts.create_prompt_version(project_id, "baseline", "v1")
            await uow.prompts.create_prompt_version(project_id, "baseline", "v2")
            await uow.prompts.upsert_label(project_id, "baseline", "production", 1)

        # 2. Perform both new writes and mutations, then abort via exception
        with pytest.raises(RuntimeError, match="abort transaction"):
            async with uow_factory() as uow:
                await uow.prompts.create_prompt(project_id, "ephemeral")
                await uow.prompts.create_prompt_version(project_id, "ephemeral", "v1")
                await uow.prompts.upsert_label(project_id, "ephemeral", "canary", 1)
                await uow.prompts.upsert_label(project_id, "baseline", "production", 2)
                await uow.prompts.archive_prompt(project_id, "baseline")
                raise RuntimeError("abort transaction")

        # 3. Verify a fresh transaction sees the untouched baseline and none of the partial writes
        async with uow_factory() as uow:
            assert await uow.prompts.get_prompt(project_id, "ephemeral") is None
            baseline = await uow.prompts.get_prompt(project_id, "baseline")
            assert baseline is not None
            assert baseline.archived is False
            assert (
                await uow.prompts.get_label_version(
                    project_id, "baseline", "production"
                )
                == 1
            )

    @pytest.mark.asyncio
    async def test_restore_prompt_clears_archive_state_and_is_idempotent(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        from datetime import datetime, timezone

        t1 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 10, 11, 0, tzinfo=timezone.utc)
        t4 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "restorable", created_at=t1)
            await uow.prompts.archive_prompt(project_id, "restorable", archived_at=t2)

        async with uow_factory() as uow:
            assert await uow.prompts.restore_prompt(project_id, "missing") is None
            restored = await uow.prompts.restore_prompt(
                project_id, "restorable", updated_at=t3
            )
            assert restored is not None
            assert restored.archived is False
            assert restored.archived_at is None
            assert restored.updated_at == t3

            # Restoring an already-active prompt preserves updated_at
            noop = await uow.prompts.restore_prompt(
                project_id, "restorable", updated_at=t4
            )
            assert noop is not None
            assert noop.archived is False
            assert noop.updated_at == t3


class TestMockPromptRepositoryContract(PromptRepositoryContractTests):
    """Run the shared Prompt repository contract suite against MockPromptRepository."""

    @pytest.fixture()
    def uow_factory(self) -> UowFactory:
        repo = MockPromptRepository()
        return lambda: MockUnitOfWork(prompts=repo)

    @pytest.fixture()
    def project_id(self) -> UUID:
        return uuid4()

    @pytest.fixture()
    def other_project_id(self) -> UUID:
        return uuid4()
