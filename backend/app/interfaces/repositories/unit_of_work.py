from types import TracebackType
from typing import Protocol, Self

from app.interfaces.repositories.auth_repository import AuthRepositoryProtocol
from app.interfaces.repositories.project_repository import ProjectRepositoryProtocol
from app.interfaces.repositories.prompt_repository import PromptRepositoryProtocol


class UnitOfWorkProtocol(Protocol):
    """Transaction boundary contract for storage-agnostic repositories.

    Non-reentrant: callers must not nest ``async with uow:`` blocks.
    Repository attributes are extended incrementally as each async slice lands.
    """

    @property
    def auth(self) -> AuthRepositoryProtocol: ...

    @property
    def projects(self) -> ProjectRepositoryProtocol: ...

    @property
    def prompts(self) -> PromptRepositoryProtocol: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...
