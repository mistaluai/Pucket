from types import TracebackType
from typing import Any, Protocol, Self

from app.repositories.mock.api_key_mock_repository import MockApiKeyRepository
from app.repositories.mock.auth_mock_repository import MockAuthRepository
from app.repositories.mock.evaluation_mock_repository import MockEvaluationRepository
from app.repositories.mock.experiment_mock_repository import MockExperimentRepository
from app.repositories.mock.project_mock_repository import MockProjectRepository
from app.repositories.mock.prompt_mock_repository import MockPromptRepository


class SnapshotableRepository(Protocol):
    """Protocol for in-memory repositories supporting transactional snapshots."""

    def snapshot_state(self) -> dict[str, Any]: ...

    def restore_state(self, snapshot: dict[str, Any]) -> None: ...


class MockUnitOfWork:
    """In-memory UnitOfWork with deep-copy snapshot rollback on exception."""

    def __init__(
        self,
        *,
        auth: MockAuthRepository | None = None,
        api_keys: MockApiKeyRepository | None = None,
        projects: MockProjectRepository | None = None,
        prompts: MockPromptRepository | None = None,
        evaluations: MockEvaluationRepository | None = None,
        experiments: MockExperimentRepository | None = None,
    ) -> None:
        self._auth = auth
        self._api_keys = api_keys
        self._projects = projects
        self._prompts = prompts
        self._evaluations = evaluations
        self._experiments = experiments
        self._active = False
        self._snapshots: list[tuple[SnapshotableRepository, dict[str, Any]]] = []

    @property
    def auth(self) -> MockAuthRepository:
        if self._auth is None:
            raise RuntimeError("Auth repository is not attached to this UnitOfWork.")
        return self._auth

    @property
    def api_keys(self) -> MockApiKeyRepository:
        if self._api_keys is None:
            raise RuntimeError("API key repository is not attached to this UnitOfWork.")
        return self._api_keys

    @property
    def projects(self) -> MockProjectRepository:
        if self._projects is None:
            raise RuntimeError("Project repository is not attached to this UnitOfWork.")
        return self._projects

    @property
    def prompts(self) -> MockPromptRepository:
        if self._prompts is None:
            raise RuntimeError("Prompt repository is not attached to this UnitOfWork.")
        return self._prompts

    @property
    def evaluations(self) -> MockEvaluationRepository:
        if self._evaluations is None:
            raise RuntimeError(
                "Evaluation repository is not attached to this UnitOfWork."
            )
        return self._evaluations

    @property
    def experiments(self) -> MockExperimentRepository:
        if self._experiments is None:
            raise RuntimeError(
                "Experiment repository is not attached to this UnitOfWork."
            )
        return self._experiments

    def _attached_repositories(self) -> list[SnapshotableRepository]:
        repos: list[SnapshotableRepository] = []
        for repo in (
            self._auth,
            self._api_keys,
            self._projects,
            self._prompts,
            self._evaluations,
            self._experiments,
        ):
            if repo is not None:
                repos.append(repo)
        return repos

    async def __aenter__(self) -> Self:
        if self._active:
            raise RuntimeError(
                "UnitOfWork is not reentrant; cannot enter an active transaction."
            )
        self._snapshots = [
            (repo, repo.snapshot_state()) for repo in self._attached_repositories()
        ]
        self._active = True
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        try:
            if exc_type is not None:
                await self.rollback()
            else:
                await self.commit()
        finally:
            self._active = False
            self._snapshots = []

    async def commit(self) -> None:
        if not self._active:
            raise RuntimeError("Cannot commit outside an active UnitOfWork.")
        self._snapshots = [
            (repo, repo.snapshot_state()) for repo in self._attached_repositories()
        ]

    async def rollback(self) -> None:
        if not self._active:
            raise RuntimeError("Cannot rollback outside an active UnitOfWork.")
        for repo, snapshot in reversed(self._snapshots):
            repo.restore_state(snapshot)
