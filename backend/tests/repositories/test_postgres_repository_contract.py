from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import cast
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.models import Run, RunIdempotencyKey, RunPayload
from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.schemas.evaluations import CreateRunRequest
from app.services.errors import ConflictError
from app.services.evaluation_service import EvaluationService
from tests.repositories.postgres_test_support import seed_projects, seed_user_records
from tests.repositories.test_api_key_repository_contract import (
    ApiKeyRepositoryContractTests,
)
from tests.repositories.test_auth_repository_contract import (
    AuthRepositoryContractTests,
)
from tests.repositories.test_evaluation_repository_contract import (
    EvaluationRepositoryContractTests,
)
from tests.repositories.test_experiment_repository_contract import (
    ExperimentRepositoryContractTests,
)
from tests.repositories.test_project_repository_contract import (
    ProjectRepositoryContractTests,
)
from tests.repositories.test_prompt_repository_contract import (
    PromptRepositoryContractTests,
)

pytestmark = pytest.mark.postgres

UowFactory = Callable[[], UnitOfWorkProtocol]


class TestPostgresAuthRepositoryContract(AuthRepositoryContractTests):
    @pytest.fixture()
    def uow_factory(self, postgres_uow_factory: UowFactory) -> UowFactory:
        return postgres_uow_factory


class TestPostgresApiKeyRepositoryContract(ApiKeyRepositoryContractTests):
    @pytest.fixture()
    def uow_factory(self, postgres_uow_factory: UowFactory) -> UowFactory:
        return postgres_uow_factory

    @pytest_asyncio.fixture()
    async def fixture_user_ids(self, postgres_uow_factory: UowFactory) -> list[UUID]:
        return await seed_user_records(postgres_uow_factory, 1)

    @pytest.fixture()
    def creator_id(self, fixture_user_ids: list[UUID]) -> UUID:
        return fixture_user_ids[0]

    @pytest_asyncio.fixture()
    async def fixture_project_ids(
        self, postgres_uow_factory: UowFactory, creator_id: UUID
    ) -> list[UUID]:
        return await seed_projects(postgres_uow_factory, [creator_id, creator_id])

    @pytest.fixture()
    def project_id(self, fixture_project_ids: list[UUID]) -> UUID:
        return fixture_project_ids[0]

    @pytest.fixture()
    def other_project_id(self, fixture_project_ids: list[UUID]) -> UUID:
        return fixture_project_ids[1]

    @pytest.mark.asyncio
    async def test_create_run_persists_user_id_and_api_key_id(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
        creator_id: UUID,
    ) -> None:
        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "attributed-prompt")
            version = await uow.prompts.create_prompt_version(
                project_id, "attributed-prompt", "Hello {{name}}"
            )
            api_key = await uow.api_keys.create_api_key(
                project_id=project_id,
                name="sdk-run-key",
                key_prefix="pck_key_run1",
                key_hash="h" * 64,
                created_by=creator_id,
            )
            user_run = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=version.id,
                source="playground",
                status="success",
                model="gpt-4.1",
                latency_ms=10,
                user_id=creator_id,
            )
            key_run = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=version.id,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=12,
                api_key_id=api_key.id,
            )

        assert user_run.user_id == creator_id
        assert user_run.api_key_id is None
        assert key_run.api_key_id == api_key.id
        assert key_run.user_id is None

        async with uow_factory() as uow:
            fetched_user_run = await uow.evaluations.get_run(project_id, user_run.id)
            fetched_key_run = await uow.evaluations.get_run(project_id, key_run.id)
            assert (
                fetched_user_run is not None and fetched_user_run.user_id == creator_id
            )
            assert (
                fetched_key_run is not None and fetched_key_run.api_key_id == api_key.id
            )

    @pytest.mark.asyncio
    async def test_concurrent_idempotent_create_run_persists_exactly_one_run(
        self,
        postgres_db: AsyncEngine,
        uow_factory: UowFactory,
        project_id: UUID,
        other_project_id: UUID,
        creator_id: UUID,
    ) -> None:
        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "idem-prompt")
            version = await uow.prompts.create_prompt_version(
                project_id, "idem-prompt", "Hello"
            )
            await uow.prompts.create_prompt(other_project_id, "idem-prompt-other")
            other_version = await uow.prompts.create_prompt_version(
                other_project_id, "idem-prompt-other", "Hello"
            )

        both_checked = asyncio.Event()
        arrived = 0

        class _BarrierEvaluations:
            def __init__(self, inner: object) -> None:
                self._inner = inner

            async def get_run_by_idempotency_key(self, pid: UUID, key: str) -> object:
                nonlocal arrived
                result = await getattr(self._inner, "get_run_by_idempotency_key")(
                    pid, key
                )
                if result is None and arrived < 2:
                    arrived += 1
                    if arrived == 2:
                        both_checked.set()
                    await asyncio.wait_for(both_checked.wait(), timeout=5.0)
                return result

            def __getattr__(self, name: str) -> object:
                return getattr(self._inner, name)

        class _BarrierUoW:
            def __init__(self, inner: UnitOfWorkProtocol) -> None:
                self._inner = inner

            @property
            def evaluations(self) -> object:
                return _BarrierEvaluations(self._inner.evaluations)

            async def __aenter__(self) -> "_BarrierUoW":
                await self._inner.__aenter__()
                return self

            async def __aexit__(self, *args: object) -> None:
                await self._inner.__aexit__(*args)  # type: ignore[arg-type]

            def __getattr__(self, name: str) -> object:
                return getattr(self._inner, name)

        req = CreateRunRequest(
            prompt_version_id=version.id,
            source="sdk",
            status="success",
            model="gpt-4.1",
            latency_ms=42,
        )
        svc1 = EvaluationService(cast(UnitOfWorkProtocol, _BarrierUoW(uow_factory())))
        svc2 = EvaluationService(cast(UnitOfWorkProtocol, _BarrierUoW(uow_factory())))

        (run1, created1), (run2, created2) = await asyncio.gather(
            svc1.record_run(project_id, req, idempotency_key="retry-key-1"),
            svc2.record_run(project_id, req, idempotency_key="retry-key-1"),
        )
        assert run1.id == run2.id
        assert sorted([created1, created2]) == [False, True]

        # Reusing the same key with a different payload raises ConflictError
        with pytest.raises(ConflictError) as mismatch_exc:
            await EvaluationService(uow_factory()).record_run(
                project_id,
                CreateRunRequest(
                    prompt_version_id=version.id,
                    source="sdk",
                    status="success",
                    model="gpt-4.1",
                    latency_ms=999,
                ),
                idempotency_key="retry-key-1",
            )
        assert mismatch_exc.value.code == "IDEMPOTENCY_KEY_PAYLOAD_MISMATCH"

        # Same key in a different project is completely isolated
        other_svc = EvaluationService(uow_factory())
        other_run, other_created = await other_svc.record_run(
            other_project_id,
            CreateRunRequest(
                prompt_version_id=other_version.id,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=10,
            ),
            idempotency_key="retry-key-1",
        )
        assert other_created is True
        assert other_run.id != run1.id

        # Rolled-back write must not leave behind a dangling idempotency key
        with pytest.raises(RuntimeError, match="abort-after-key"):
            async with uow_factory() as uow:
                await uow.evaluations.create_run(
                    project_id=project_id,
                    prompt_version_id=version.id,
                    source="sdk",
                    status="success",
                    model="gpt-4.1",
                    latency_ms=10,
                    idempotency_key="rolled-back-key",
                )
                raise RuntimeError("abort-after-key")
        async with uow_factory() as uow:
            assert (
                await uow.evaluations.get_run_by_idempotency_key(
                    project_id, "rolled-back-key"
                )
                is None
            )

        async with postgres_db.connect() as conn:
            run_count = await conn.scalar(
                select(func.count())
                .select_from(Run)
                .where(Run.project_id == project_id)
            )
            payload_count = await conn.scalar(
                select(func.count())
                .select_from(RunPayload)
                .where(RunPayload.run_id == run1.id)
            )
            key_count = await conn.scalar(
                select(func.count())
                .select_from(RunIdempotencyKey)
                .where(RunIdempotencyKey.project_id == project_id)
            )
        assert run_count == 1
        assert payload_count == 1
        assert key_count == 1


class TestPostgresProjectRepositoryContract(ProjectRepositoryContractTests):
    @pytest_asyncio.fixture()
    async def fixture_user_ids(self, postgres_uow_factory: UowFactory) -> list[UUID]:
        return await seed_user_records(postgres_uow_factory, 3)

    @pytest.fixture()
    def owner_id(self, fixture_user_ids: list[UUID]) -> UUID:
        return fixture_user_ids[0]

    @pytest.fixture()
    def collab_id(self, fixture_user_ids: list[UUID]) -> UUID:
        return fixture_user_ids[1]

    @pytest.fixture()
    def other_user_id(self, fixture_user_ids: list[UUID]) -> UUID:
        return fixture_user_ids[2]

    @pytest.fixture()
    def uow_factory(self, postgres_uow_factory: UowFactory) -> UowFactory:
        return postgres_uow_factory

    @pytest.mark.asyncio
    async def test_delete_project_soft_deletes_with_prompts_labels_experiments_and_runs(
        self,
        uow_factory: UowFactory,
        owner_id: UUID,
    ) -> None:
        async with uow_factory() as uow:
            project = await uow.projects.create_project(
                "Full Project", owner_id=owner_id
            )
            prompt = await uow.prompts.create_prompt(project.id, "welcome")
            version = await uow.prompts.create_prompt_version(
                project.id, "welcome", "Hello"
            )
            await uow.prompts.upsert_label(project.id, "welcome", "production", 1)
            experiment = await uow.experiments.create_experiment(
                project_id=project.id,
                prompt_id=prompt.id,
                prompt_name="welcome",
                name="exp-1",
                fallback_type="version",
                fallback_version_id=version.id,
            )
            await uow.experiments.create_variant(
                project_id=project.id,
                experiment_id=experiment.id,
                prompt_version_id=version.id,
                version_number=1,
                key="control",
                traffic_weight=100,
            )
            await uow.evaluations.create_run(
                project_id=project.id,
                prompt_version_id=version.id,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=42,
            )

        async with uow_factory() as uow:
            assert await uow.projects.delete_project(project.id) is True
            assert await uow.projects.delete_project(project.id) is False

        async with uow_factory() as uow:
            assert await uow.projects.get_project(project.id) is None
            assert await uow.projects.list_projects_for_user(owner_id) == ([], None)
            assert await uow.projects.list_members(project.id) == ([], None)
            assert await uow.projects.remove_member(project.id, owner_id) is False


class _PostgresProjectScopedContract:
    @pytest_asyncio.fixture()
    async def user_ids(self, postgres_uow_factory: UowFactory) -> list[UUID]:
        return await seed_user_records(postgres_uow_factory, 3)

    @pytest_asyncio.fixture()
    async def project_ids(
        self, postgres_uow_factory: UowFactory, user_ids: list[UUID]
    ) -> list[UUID]:
        return await seed_projects(postgres_uow_factory, user_ids[:2])

    @pytest.fixture()
    def actor_id(self, user_ids: list[UUID]) -> UUID:
        return user_ids[2]

    @pytest.fixture()
    def project_id(self, project_ids: list[UUID]) -> UUID:
        return project_ids[0]

    @pytest.fixture()
    def other_project_id(self, project_ids: list[UUID]) -> UUID:
        return project_ids[1]

    @pytest.fixture()
    def uow_factory(self, postgres_uow_factory: UowFactory) -> UowFactory:
        return postgres_uow_factory


class TestPostgresPromptRepositoryContract(
    _PostgresProjectScopedContract, PromptRepositoryContractTests
):
    @pytest.mark.asyncio
    async def test_create_prompt_version_supports_non_user_actor_types(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        api_key_actor = uuid4()
        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "actor-test")
            v1 = await uow.prompts.create_prompt_version(
                project_id=project_id,
                prompt_name="actor-test",
                template="By API key",
                created_by=api_key_actor,
                created_by_type="api_key",
            )
            v2 = await uow.prompts.create_prompt_version(
                project_id=project_id,
                prompt_name="actor-test",
                template="Anonymous",
                created_by=None,
                created_by_type=None,
            )

        assert v1.created_by == api_key_actor
        assert v1.created_by_type == "api_key"
        assert v2.created_by is None
        assert v2.created_by_type is None


class TestPostgresEvaluationRepositoryContract(
    _PostgresProjectScopedContract, EvaluationRepositoryContractTests
):
    @pytest.mark.asyncio
    async def test_create_run_allows_error_and_timeout_without_error_code(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "run-errors")
            version = await uow.prompts.create_prompt_version(
                project_id, "run-errors", "Template"
            )
            err_run = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=version.id,
                source="sdk",
                status="error",
                model="gpt-4.1",
                latency_ms=120,
            )
            timeout_run = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=version.id,
                source="sdk",
                status="timeout",
                model="gpt-4.1",
                latency_ms=5000,
            )

        assert err_run.status == "error"
        assert err_run.error_code is None
        assert timeout_run.status == "timeout"
        assert timeout_run.error_code is None

    @pytest.mark.asyncio
    async def test_create_run_rejects_duplicate_run_id(
        self,
        uow_factory: UowFactory,
        project_id: UUID,
    ) -> None:
        fixed_run_id = uuid4()
        async with uow_factory() as uow:
            await uow.prompts.create_prompt(project_id, "dup-run")
            version = await uow.prompts.create_prompt_version(
                project_id, "dup-run", "Template"
            )
            created = await uow.evaluations.create_run(
                project_id=project_id,
                prompt_version_id=version.id,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=50,
                run_id=fixed_run_id,
            )

        with pytest.raises(DuplicateEntityError):
            async with uow_factory() as uow:
                await uow.evaluations.create_run(
                    project_id=project_id,
                    prompt_version_id=version.id,
                    source="sdk",
                    status="success",
                    model="gpt-4.1",
                    latency_ms=50,
                    run_id=fixed_run_id,
                    created_at=created.created_at,
                )


class TestPostgresExperimentRepositoryContract(
    _PostgresProjectScopedContract, ExperimentRepositoryContractTests
):
    pass
