from interfaces.services.prompt_service import PromptServiceProtocol
from interfaces.services.prompt_version_service import PromptVersionServiceProtocol
from repositories.mock.prompt_mock_repository import MockPromptRepository
from services.mock.prompt_mock import PromptService
from services.mock.prompt_version_mock import PromptVersionService

_mock_prompt_repository = MockPromptRepository()
_prompt_service = PromptService(_mock_prompt_repository)
_prompt_version_service = PromptVersionService(_mock_prompt_repository)


def get_prompt_repository() -> MockPromptRepository:
    """Return the shared in-memory prompt repository instance."""
    return _mock_prompt_repository


def get_prompt_service() -> PromptServiceProtocol:
    """Return the shared PromptService instance."""
    return _prompt_service


def get_prompt_version_service() -> PromptVersionServiceProtocol:
    """Return the shared PromptVersionService instance."""
    return _prompt_version_service
