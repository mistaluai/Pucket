from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

import pytest
import pytest_asyncio

from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from tests.repositories.postgres_test_support import seed_projects, seed_user_records
from tests.repositories.test_auth_repository_contract import (
    AuthRepositoryContractTests,
)
from tests.repositories.test_evaluation_repository_contract import (
    EvaluationRepositoryContractTests,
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
    pass


class TestPostgresEvaluationRepositoryContract(
    _PostgresProjectScopedContract, EvaluationRepositoryContractTests
):
    pass
