from __future__ import annotations

from types import TracebackType
from typing import TYPE_CHECKING, Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.interfaces.repositories.api_key_repository import ApiKeyRepositoryProtocol
from app.interfaces.repositories.auth_repository import AuthRepositoryProtocol
from app.interfaces.repositories.evaluation_repository import (
    EvaluationRepositoryProtocol,
)
from app.interfaces.repositories.experiment_repository import (
    ExperimentRepositoryProtocol,
)
from app.interfaces.repositories.project_repository import ProjectRepositoryProtocol
from app.interfaces.repositories.prompt_repository import PromptRepositoryProtocol
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol

if TYPE_CHECKING:
    from app.repositories.postgres.api_key_repository import PostgresApiKeyRepository
    from app.repositories.postgres.auth_repository import PostgresAuthRepository
    from app.repositories.postgres.evaluation_repository import (
        PostgresEvaluationRepository,
    )
    from app.repositories.postgres.experiment_repository import (
        PostgresExperimentRepository,
    )
    from app.repositories.postgres.project_repository import PostgresProjectRepository
    from app.repositories.postgres.prompt_repository import PostgresPromptRepository

    _RepositoryTuple = tuple[
        PostgresAuthRepository,
        PostgresApiKeyRepository,
        PostgresProjectRepository,
        PostgresPromptRepository,
        PostgresEvaluationRepository,
        PostgresExperimentRepository,
    ]


class PostgresUnitOfWork(UnitOfWorkProtocol):
    """A sequentially reusable, non-reentrant transaction boundary."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._session: AsyncSession | None = None
        self._repositories: _RepositoryTuple | None = None
        self._entered = False

    async def __aenter__(self) -> Self:
        if self._entered:
            raise RuntimeError("UnitOfWork is not reentrant")
        self._session = self._session_factory()
        from app.repositories.postgres.api_key_repository import (
            PostgresApiKeyRepository,
        )
        from app.repositories.postgres.auth_repository import PostgresAuthRepository
        from app.repositories.postgres.evaluation_repository import (
            PostgresEvaluationRepository,
        )
        from app.repositories.postgres.experiment_repository import (
            PostgresExperimentRepository,
        )
        from app.repositories.postgres.project_repository import (
            PostgresProjectRepository,
        )
        from app.repositories.postgres.prompt_repository import PostgresPromptRepository

        self._repositories = (
            PostgresAuthRepository(self._session),
            PostgresApiKeyRepository(self._session),
            PostgresProjectRepository(self._session),
            PostgresPromptRepository(self._session),
            PostgresEvaluationRepository(self._session),
            PostgresExperimentRepository(self._session),
        )
        self._entered = True
        return self

    def _active_repositories(self) -> _RepositoryTuple:
        if not self._entered or self._repositories is None:
            raise RuntimeError("UnitOfWork is not active")
        return self._repositories

    @property
    def auth(self) -> AuthRepositoryProtocol:
        return self._active_repositories()[0]

    @property
    def api_keys(self) -> ApiKeyRepositoryProtocol:
        return self._active_repositories()[1]

    @property
    def projects(self) -> ProjectRepositoryProtocol:
        return self._active_repositories()[2]

    @property
    def prompts(self) -> PromptRepositoryProtocol:
        return self._active_repositories()[3]

    @property
    def evaluations(self) -> EvaluationRepositoryProtocol:
        return self._active_repositories()[4]

    @property
    def experiments(self) -> ExperimentRepositoryProtocol:
        return self._active_repositories()[5]

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        try:
            if exc_type is None:
                await self.commit()
            else:
                await self.rollback()
        finally:
            assert self._session is not None
            await self._session.close()
            self._session = None
            self._repositories = None
            self._entered = False

    async def commit(self) -> None:
        if not self._entered or self._session is None:
            raise RuntimeError("UnitOfWork is not active")
        await self._session.commit()

    async def rollback(self) -> None:
        if not self._entered or self._session is None:
            raise RuntimeError("UnitOfWork is not active")
        await self._session.rollback()
