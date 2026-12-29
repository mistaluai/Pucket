from types import TracebackType
from typing import Protocol, Self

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


class UnitOfWorkProtocol(Protocol):
    """Transaction boundary contract for storage-agnostic repositories.

    Non-reentrant: callers must not nest ``async with uow:`` blocks.
    """

    @property
    def auth(self) -> AuthRepositoryProtocol: ...

    @property
    def api_keys(self) -> ApiKeyRepositoryProtocol: ...

    @property
    def projects(self) -> ProjectRepositoryProtocol: ...

    @property
    def prompts(self) -> PromptRepositoryProtocol: ...

    @property
    def evaluations(self) -> EvaluationRepositoryProtocol: ...

    @property
    def experiments(self) -> ExperimentRepositoryProtocol: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...
