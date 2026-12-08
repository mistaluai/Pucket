from interfaces.services.auth import AuthServiceProtocol
from interfaces.services.prompt_label_service import PromptLabelServiceProtocol
from interfaces.services.prompt_service import PromptServiceProtocol
from interfaces.services.prompt_version_service import PromptVersionServiceProtocol
from repositories.mock.auth_mock_repository import MockAuthRepository
from repositories.mock.prompt_mock_repository import MockPromptRepository
from services.mock.auth_mock import AuthService
from services.mock.prompt_label_mock import PromptLabelService
from services.mock.prompt_mock import PromptService
from services.mock.prompt_version_mock import PromptVersionService

_mock_auth_repository = MockAuthRepository()
_auth_service = AuthService(_mock_auth_repository)

_mock_prompt_repository = MockPromptRepository()
_prompt_service = PromptService(_mock_prompt_repository)
_prompt_version_service = PromptVersionService(_mock_prompt_repository)
_prompt_label_service = PromptLabelService(_mock_prompt_repository)


def get_auth_repository() -> MockAuthRepository:
    """Return the shared in-memory auth repository instance."""
    return _mock_auth_repository


def get_auth_service() -> AuthServiceProtocol:
    """Return the shared AuthService instance."""
    return _auth_service


def get_prompt_repository() -> MockPromptRepository:
    """Return the shared in-memory prompt repository instance."""
    return _mock_prompt_repository


def get_prompt_service() -> PromptServiceProtocol:
    """Return the shared PromptService instance."""
    return _prompt_service


def get_prompt_version_service() -> PromptVersionServiceProtocol:
    """Return the shared PromptVersionService instance."""
    return _prompt_version_service


def get_prompt_label_service() -> PromptLabelServiceProtocol:
    """Return the shared PromptLabelService instance."""
    return _prompt_label_service
