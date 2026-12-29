from __future__ import annotations

from collections.abc import Callable
from uuid import UUID, uuid4

import pytest
import pytest_asyncio

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from tests.repositories.postgres_test_support import seed_projects, seed_user_records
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
