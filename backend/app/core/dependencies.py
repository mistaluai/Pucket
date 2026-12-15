from typing import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from interfaces.services.auth_service import AuthServiceProtocol
from interfaces.services.auth_token_resolver import AuthTokenResolverProtocol
from interfaces.services.project_service import ProjectServiceProtocol
from interfaces.services.prompt_label_service import PromptLabelServiceProtocol
from interfaces.services.prompt_service import PromptServiceProtocol
from interfaces.services.prompt_version_service import PromptVersionServiceProtocol
from interfaces.services.prompt_comparison_service import (
    PromptComparisonServiceProtocol,
)
from repositories.mock.auth_mock_repository import MockAuthRepository, UserRecord
from repositories.mock.project_mock_repository import (
    MockProjectRepository,
    ProjectMemberRecord,
)
from repositories.mock.prompt_mock_repository import MockPromptRepository
from repositories.mock.evaluation_mock_repository import MockEvaluationRepository
from schemas.projects import ProjectRole, ROLE_RANK
from services.errors import ForbiddenError, NotFoundError, UnauthorizedError
from security.clock import SystemClock
from security.password_hasher import PasswordHasher
from security.token_generator import TokenGenerator
from services.auth_service import AuthService
from services.mock.project_mock import ProjectService
from services.mock.prompt_label_mock import PromptLabelService
from services.mock.prompt_mock import PromptService as MockPromptService
from services.prompt_service import PromptService
from services.mock.prompt_version_mock import PromptVersionService
from services.mock.prompt_comparison_mock import PromptComparisonService

from interfaces.services.evaluation_service import EvaluationServiceProtocol
from services.mock.evaluation_mock import EvaluationService

_bearer_scheme = HTTPBearer(auto_error=False)

_mock_auth_repository = MockAuthRepository()
_auth_service = AuthService(
    users=_mock_auth_repository,
    sessions=_mock_auth_repository,
    password_hasher=PasswordHasher(),
    token_generator=TokenGenerator(),
    clock=SystemClock(),
)

_mock_project_repository = MockProjectRepository()
_project_service = ProjectService(_mock_project_repository, _mock_auth_repository)

_mock_prompt_repository = MockPromptRepository()
_mock_evaluation_repository = MockEvaluationRepository(
    prompt_repository=_mock_prompt_repository
)
_mock_prompt_service = MockPromptService(_mock_prompt_repository)
_prompt_service = PromptService(_mock_prompt_repository)
_prompt_version_service = PromptVersionService(_mock_prompt_repository)
_prompt_label_service = PromptLabelService(_mock_prompt_repository)
_prompt_comparison_service = PromptComparisonService(_mock_prompt_repository)

_evaluation_service = EvaluationService(_mock_evaluation_repository)


def get_auth_repository() -> MockAuthRepository:
    """Return the shared in-memory auth repository instance."""
    return _mock_auth_repository


def get_auth_service() -> AuthServiceProtocol:
    """Return the shared AuthService instance."""
    return _auth_service


def get_auth_token_resolver() -> AuthTokenResolverProtocol:
    return _auth_service


def get_project_repository() -> MockProjectRepository:
    """Return the shared in-memory project repository instance."""
    return _mock_project_repository


def get_project_service() -> ProjectServiceProtocol:
    """Return the shared ProjectService instance."""
    return _project_service


def get_prompt_repository() -> MockPromptRepository:
    """Return the shared in-memory prompt repository instance."""
    return _mock_prompt_repository


def get_evaluation_repository() -> MockEvaluationRepository:
    """Return the shared in-memory evaluation repository instance."""
    return _mock_evaluation_repository


def get_prompt_service() -> PromptServiceProtocol:
    """Return the legacy mock service for mock-only callers."""
    return _mock_prompt_service


def get_production_prompt_service() -> PromptServiceProtocol:
    """Return the shared production PromptService instance."""
    return _prompt_service


def get_prompt_version_service() -> PromptVersionServiceProtocol:
    """Return the shared PromptVersionService instance."""
    return _prompt_version_service


def get_prompt_label_service() -> PromptLabelServiceProtocol:
    """Return the shared PromptLabelService instance."""
    return _prompt_label_service


def get_prompt_comparison_service() -> PromptComparisonServiceProtocol:
    """Return the shared PromptComparisonService instance."""
    return _prompt_comparison_service


def get_evaluation_service() -> EvaluationServiceProtocol:
    """Return the shared EvaluationService instance."""
    return _evaluation_service


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    auth_service: AuthTokenResolverProtocol = Depends(get_auth_token_resolver),
) -> UserRecord:
    """Resolve the currently authenticated user from the Bearer token."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Missing or invalid authorization header")

    return await auth_service.resolve_token(credentials.credentials)


def require_project_role(min_role: ProjectRole) -> Callable:
    """Dependency factory enforcing project existence and minimum RBAC role."""

    async def _dependency(
        project_id: str,
        current_user: UserRecord = Depends(get_current_user),
        project_repo: MockProjectRepository = Depends(get_project_repository),
    ) -> ProjectMemberRecord:
        if project_repo.get_project(project_id) is None:
            raise NotFoundError(f"Project '{project_id}' not found.")

        member = project_repo.get_member(project_id, current_user.id)
        if member is None:
            raise ForbiddenError("You are not a member of this project.")

        if ROLE_RANK[member.role] < ROLE_RANK[min_role]:
            raise ForbiddenError(
                f"Requires '{min_role.value}' role (your role: '{member.role.value}')."
            )

        return member

    return _dependency
