from typing import Callable, cast
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.services.api_key_service import ApiKeyServiceProtocol
from app.interfaces.services.auth_service import AuthServiceProtocol
from app.interfaces.services.auth_token_resolver import AuthTokenResolverProtocol
from app.interfaces.services.evaluation_service import EvaluationServiceProtocol
from app.interfaces.services.experiment_service import ExperimentServiceProtocol
from app.interfaces.services.experiment_metrics_service import (
    ExperimentMetricsServiceProtocol,
)
from app.interfaces.services.project_service import ProjectServiceProtocol
from app.interfaces.services.prompt_comparison_service import (
    PromptComparisonServiceProtocol,
)
from app.interfaces.services.prompt_label_service import PromptLabelServiceProtocol
from app.interfaces.services.prompt_service import PromptServiceProtocol
from app.interfaces.services.prompt_version_service import PromptVersionServiceProtocol
from app.models.auth import UserRecord
from app.models.constants import API_KEY_PREFIX
from app.models.context import ExecutionContext
from app.models.project import ProjectMemberRecord, ProjectRole
from app.repositories.mock.api_key_mock_repository import MockApiKeyRepository
from app.repositories.mock.auth_mock_repository import MockAuthRepository
from app.repositories.mock.evaluation_mock_repository import MockEvaluationRepository
from app.repositories.mock.experiment_mock_repository import MockExperimentRepository
from app.repositories.mock.project_mock_repository import MockProjectRepository
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.repositories.postgres.unit_of_work import PostgresUnitOfWork
from app.security.clock import SystemClock
from app.security.password_hasher import PasswordHasher
from app.security.token_generator import TokenGenerator
from app.services.api_key_service import ApiKeyService
from app.services.auth_service import AuthService
from app.services.errors import ForbiddenError, UnauthorizedError
from app.services.evaluation_service import EvaluationService
from app.services.experiment_service import ExperimentService
from app.services.experiment_metrics_service import ExperimentMetricsService
from app.services.project_authorizer import ProjectAuthorizer
from app.services.project_service import ProjectService
from app.services.prompt_comparison_service import PromptComparisonService
from app.services.prompt_label_service import PromptLabelService
from app.services.prompt_service import PromptService
from app.services.prompt_version_service import PromptVersionService
from app.core.logging import user_id_var

_bearer_scheme = HTTPBearer(auto_error=False)

_password_hasher = PasswordHasher()
_token_generator = TokenGenerator()
_system_clock = SystemClock()
_project_authorizer = ProjectAuthorizer()

_mock_auth_repository = MockAuthRepository()
_mock_project_repository = MockProjectRepository()
_mock_api_key_repository = MockApiKeyRepository(
    project_repository=_mock_project_repository
)
_mock_prompt_repository = MockPromptRepository()
_mock_evaluation_repository = MockEvaluationRepository(
    prompt_repository=_mock_prompt_repository
)
_mock_experiment_repository = MockExperimentRepository(
    prompt_repository=_mock_prompt_repository
)


def get_app_settings(request: Request) -> Settings:
    """Return Settings from app.state, falling back to cached defaults."""
    state_settings = getattr(request.app.state, "settings", None)
    if isinstance(state_settings, Settings):
        return state_settings
    return get_settings()


def get_auth_repository() -> MockAuthRepository:
    """Return the shared in-memory auth repository instance."""
    return _mock_auth_repository


def get_api_key_repository() -> MockApiKeyRepository:
    """Return the shared in-memory API key repository instance."""
    return _mock_api_key_repository


def get_project_repository() -> MockProjectRepository:
    """Return the shared in-memory project repository instance."""
    return _mock_project_repository


def get_prompt_repository() -> MockPromptRepository:
    """Return the shared in-memory prompt repository instance."""
    return _mock_prompt_repository


def get_evaluation_repository() -> MockEvaluationRepository:
    """Return the shared in-memory evaluation repository instance."""
    return _mock_evaluation_repository


def get_experiment_repository() -> MockExperimentRepository:
    """Return the shared in-memory experiment repository instance."""
    return _mock_experiment_repository


def get_project_authorizer() -> ProjectAuthorizer:
    """Return the shared ProjectAuthorizer policy instance."""
    return _project_authorizer


def get_unit_of_work(request: Request = cast(Request, None)) -> UnitOfWorkProtocol:
    """Return the production UoW when the app owns a database engine.

    Direct calls without an application request retain mock wiring for unit tests.
    """
    session_factory = getattr(getattr(request, "app", None), "state", None)
    session_factory = getattr(session_factory, "db_session_factory", None)
    if session_factory is not None:
        return PostgresUnitOfWork(session_factory)
    return MockUnitOfWork(
        auth=_mock_auth_repository,
        api_keys=_mock_api_key_repository,
        projects=_mock_project_repository,
        prompts=_mock_prompt_repository,
        evaluations=_mock_evaluation_repository,
        experiments=_mock_experiment_repository,
    )


def get_auth_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
    settings: Settings = Depends(get_app_settings),
) -> AuthServiceProtocol:
    """Return an AuthService bound to the request's UnitOfWork."""
    return AuthService(
        uow=uow,
        password_hasher=_password_hasher,
        token_generator=_token_generator,
        clock=_system_clock,
        access_token_ttl=settings.access_token_ttl,
    )


def get_auth_token_resolver(
    auth_service: AuthTokenResolverProtocol = Depends(get_auth_service),
) -> AuthTokenResolverProtocol:
    return auth_service


def get_api_key_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
) -> ApiKeyServiceProtocol:
    """Return an ApiKeyService bound to the request's UnitOfWork."""
    return ApiKeyService(
        uow=uow,
        key_generator=_token_generator,
        clock=_system_clock,
    )


def get_project_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
    authorizer: ProjectAuthorizer = Depends(get_project_authorizer),
) -> ProjectServiceProtocol:
    """Return a ProjectService bound to the request's UnitOfWork."""
    return ProjectService(uow=uow, authorizer=authorizer, clock=_system_clock)


def get_prompt_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
) -> PromptServiceProtocol:
    """Return a PromptService bound to the request's UnitOfWork."""
    return PromptService(uow)


def get_prompt_version_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
) -> PromptVersionServiceProtocol:
    """Return a PromptVersionService bound to the request's UnitOfWork."""
    return PromptVersionService(uow)


def get_prompt_label_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
) -> PromptLabelServiceProtocol:
    """Return a PromptLabelService bound to the request's UnitOfWork."""
    return PromptLabelService(uow)


def get_prompt_comparison_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
) -> PromptComparisonServiceProtocol:
    """Return a PromptComparisonService bound to the request's UnitOfWork."""
    return PromptComparisonService(uow)


def get_evaluation_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
    settings: Settings = Depends(get_app_settings),
) -> EvaluationServiceProtocol:
    """Return an EvaluationService bound to the request's UnitOfWork."""
    return EvaluationService(
        uow=uow,
        clock=_system_clock,
        payload_retention=settings.payload_retention,
    )


def get_experiment_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
) -> ExperimentServiceProtocol:
    return ExperimentService(uow=uow)


def get_experiment_metrics_service(
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
) -> ExperimentMetricsServiceProtocol:
    return ExperimentMetricsService(uow=uow)


def get_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> str:
    """Extract the raw Bearer token from the Authorization header."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Missing or invalid authorization header")
    return credentials.credentials


async def get_current_user(
    request: Request,
    token: str = Depends(get_bearer_token),
    auth_service: AuthTokenResolverProtocol = Depends(get_auth_token_resolver),
) -> UserRecord:
    """Resolve the currently authenticated user from the Bearer token."""
    user = await auth_service.resolve_token(token)
    request.state.user_id = user.id
    user_id_var.set(str(user.id))
    return user


async def require_execution_context(
    request: Request,
    project_id: UUID,
    token: str = Depends(get_bearer_token),
    auth_service: AuthTokenResolverProtocol = Depends(get_auth_token_resolver),
    api_key_service: ApiKeyServiceProtocol = Depends(get_api_key_service),
    uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
    authorizer: ProjectAuthorizer = Depends(get_project_authorizer),
) -> ExecutionContext:
    """Authorize either a project API key or a collaborator user session."""
    if token.startswith(API_KEY_PREFIX):
        api_key = await api_key_service.resolve_api_key(
            token,
            expected_project_id=project_id,
        )
        request.state.api_key_id = api_key.id
        return ExecutionContext(
            actor_type="api_key",
            actor_id=api_key.id,
            project_id=project_id,
            api_key_id=api_key.id,
        )

    user = await auth_service.resolve_token(token)
    request.state.user_id = user.id
    user_id_var.set(str(user.id))
    await authorizer.authorize(
        uow=uow,
        project_id=project_id,
        actor_id=user.id,
        min_role=ProjectRole.COLLABORATOR,
    )
    return ExecutionContext(
        actor_type="user",
        actor_id=user.id,
        project_id=project_id,
        user_id=user.id,
    )


def require_project_role(min_role: ProjectRole) -> Callable:
    """Dependency factory enforcing project existence and minimum RBAC role."""

    async def _dependency(
        request: Request,
        project_id: UUID,
        token: str = Depends(get_bearer_token),
        auth_service: AuthTokenResolverProtocol = Depends(get_auth_token_resolver),
        api_key_service: ApiKeyServiceProtocol = Depends(get_api_key_service),
        uow: UnitOfWorkProtocol = Depends(get_unit_of_work),
        authorizer: ProjectAuthorizer = Depends(get_project_authorizer),
    ) -> ProjectMemberRecord:
        if token.startswith(API_KEY_PREFIX):
            await api_key_service.resolve_api_key(
                token,
                expected_project_id=project_id,
                touch_last_used=False,
            )
            raise ForbiddenError(
                "API keys cannot perform this action.",
                code="API_KEY_FORBIDDEN",
            )
        current_user = await auth_service.resolve_token(token)
        request.state.user_id = current_user.id
        user_id_var.set(str(current_user.id))
        _, member = await authorizer.authorize(
            uow=uow,
            project_id=project_id,
            actor_id=current_user.id,
            min_role=min_role,
        )
        return member

    return _dependency
