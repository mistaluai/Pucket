from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.models.constants import (
    API_KEY_DISPLAY_PREFIX_LENGTH,
    API_KEY_PREFIX,
    MAX_API_KEY_NAME_LENGTH,
)
from app.models.context import ExecutionContext
from app.repositories.mock.api_key_mock_repository import MockApiKeyRepository
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.evaluation_mock_repository import MockEvaluationRepository
from app.repositories.mock.experiment_mock_repository import MockExperimentRepository
from app.repositories.mock.project_mock_repository import (
    MockProjectRepository,
    SEED_PROJECT_ID,
)
from app.repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    SEED_WELCOME_V1_ID,
)
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.api_keys import CreateApiKeyRequest
from app.schemas.evaluations import CreateRunRequest
from app.security.token_generator import TokenGenerator, hash_token
from app.services.api_key_service import ApiKeyService
from app.services.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.services.evaluation_service import EvaluationService


class _FrozenClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


@pytest.mark.asyncio
async def test_execution_context_enforces_actor_pair_invariants():
    actor_id = uuid4()
    project_id = uuid4()

    with pytest.raises(ValueError):
        ExecutionContext(actor_type="user", actor_id=actor_id, project_id=project_id)
    with pytest.raises(ValueError):
        ExecutionContext(
            actor_type="user",
            actor_id=actor_id,
            project_id=project_id,
            user_id=actor_id,
            api_key_id=uuid4(),
        )
    with pytest.raises(ValueError):
        ExecutionContext(actor_type="api_key", actor_id=actor_id, project_id=project_id)
    with pytest.raises(ValueError):
        ExecutionContext(
            actor_type="agent",
            actor_id=actor_id,
            project_id=project_id,
            user_id=actor_id,
        )


@pytest.mark.asyncio
async def test_api_key_lifecycle_hash_storage_and_resolution():
    clock = _FrozenClock(datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc))
    repo = MockApiKeyRepository()
    service = ApiKeyService(uow=MockUnitOfWork(api_keys=repo), clock=clock)

    created = await service.create_api_key(
        SEED_PROJECT_ID,
        SEED_OWNER_ID,
        CreateApiKeyRequest(name="production-sdk"),
    )
    assert created.raw_key.startswith(API_KEY_PREFIX)
    assert created.key_prefix == created.raw_key[:API_KEY_DISPLAY_PREFIX_LENGTH]

    stored = await repo.get_by_id(SEED_PROJECT_ID, created.id)
    assert stored is not None
    assert stored.key_hash == hash_token(created.raw_key)
    assert stored.key_hash != created.raw_key

    # Duplicate active name returns structured ConflictError
    with pytest.raises(ConflictError) as dup_exc:
        await service.create_api_key(
            SEED_PROJECT_ID,
            SEED_OWNER_ID,
            CreateApiKeyRequest(name="production-sdk"),
        )
    assert dup_exc.value.code == "API_KEY_ALREADY_EXISTS"

    # List response never exposes plaintext secret or hash
    listed = await service.list_api_keys(SEED_PROJECT_ID)
    assert len(listed.items) == 1
    dumped = listed.items[0].model_dump()
    assert "raw_key" not in dumped
    assert "key_hash" not in dumped

    # Resolve touches last_used_at once per debounce window
    resolved = await service.resolve_api_key(
        created.raw_key, expected_project_id=SEED_PROJECT_ID
    )
    assert resolved.id == created.id
    after_first = await repo.get_by_id(SEED_PROJECT_ID, created.id)
    assert after_first is not None and after_first.last_used_at == clock.current

    clock.current += timedelta(seconds=60)
    await service.resolve_api_key(created.raw_key, expected_project_id=SEED_PROJECT_ID)
    after_second = await repo.get_by_id(SEED_PROJECT_ID, created.id)
    assert after_second is not None and after_second.last_used_at == datetime(
        2026, 12, 20, 10, 0, tzinfo=timezone.utc
    )

    # touch_last_used=False leaves last_used_at unchanged
    clock.current += timedelta(seconds=600)
    await service.resolve_api_key(
        created.raw_key,
        expected_project_id=SEED_PROJECT_ID,
        touch_last_used=False,
    )
    after_skip = await repo.get_by_id(SEED_PROJECT_ID, created.id)
    assert after_skip is not None and after_skip.last_used_at == datetime(
        2026, 12, 20, 10, 0, tzinfo=timezone.utc
    )

    # Wrong project raises ForbiddenError
    with pytest.raises(ForbiddenError) as scope_exc:
        await service.resolve_api_key(created.raw_key, expected_project_id=uuid4())
    assert scope_exc.value.code == "API_KEY_PROJECT_MISMATCH"

    # Bad prefix or unknown key raises UnauthorizedError
    with pytest.raises(UnauthorizedError):
        await service.resolve_api_key("pck_not_an_api_key")
    with pytest.raises(UnauthorizedError):
        await service.resolve_api_key(f"{API_KEY_PREFIX}unknown")

    # Revoke is idempotent and blocks future resolution
    revoked = await service.revoke_api_key(SEED_PROJECT_ID, created.id)
    assert revoked.status == "revoked"
    with pytest.raises(UnauthorizedError) as rev_exc:
        await service.resolve_api_key(
            created.raw_key, expected_project_id=SEED_PROJECT_ID
        )
    assert rev_exc.value.code == "INVALID_API_KEY"

    with pytest.raises(NotFoundError) as nf_exc:
        await service.revoke_api_key(SEED_PROJECT_ID, uuid4())
    assert nf_exc.value.code == "API_KEY_NOT_FOUND"


@pytest.mark.asyncio
async def test_api_key_direct_call_validation_and_deleted_project_rejection():
    projects = MockProjectRepository()
    repo = MockApiKeyRepository(project_repository=projects)
    service = ApiKeyService(uow=MockUnitOfWork(api_keys=repo, projects=projects))

    oversized_request = CreateApiKeyRequest.model_construct(
        name="a" * (MAX_API_KEY_NAME_LENGTH + 1)
    )
    with pytest.raises(BadRequestError):
        await service.create_api_key(SEED_PROJECT_ID, SEED_OWNER_ID, oversized_request)

    nul_request = CreateApiKeyRequest.model_construct(name="bad\x00name")
    with pytest.raises(BadRequestError):
        await service.create_api_key(SEED_PROJECT_ID, SEED_OWNER_ID, nul_request)

    created = await service.create_api_key(
        SEED_PROJECT_ID, SEED_OWNER_ID, CreateApiKeyRequest(name="live-key")
    )
    await projects.delete_project(SEED_PROJECT_ID)
    with pytest.raises(UnauthorizedError) as exc_info:
        await service.resolve_api_key(
            created.raw_key, expected_project_id=SEED_PROJECT_ID
        )
    assert exc_info.value.code == "INVALID_API_KEY"


def test_session_token_generator_avoids_api_key_prefix():
    generator = TokenGenerator()
    for _ in range(25):
        token = generator.generate()
        assert token.startswith("pck_")
        assert not token.startswith(API_KEY_PREFIX)


@pytest.mark.asyncio
async def test_create_run_populates_actor_from_execution_context_only():
    prompts = MockPromptRepository()
    evaluations = MockEvaluationRepository(prompt_repository=prompts)
    experiments = MockExperimentRepository(prompt_repository=prompts)
    uow = MockUnitOfWork(
        prompts=prompts,
        evaluations=evaluations,
        experiments=experiments,
    )
    service = EvaluationService(uow=uow)

    api_key_id = uuid4()
    req = CreateRunRequest(
        prompt_version_id=SEED_WELCOME_V1_ID,
        source="sdk",
        status="success",
        model="gpt-4.1",
        latency_ms=100,
    )

    user_run = await service.create_run(
        SEED_PROJECT_ID,
        req,
        context=ExecutionContext(
            actor_type="user",
            actor_id=SEED_OWNER_ID,
            project_id=SEED_PROJECT_ID,
            user_id=SEED_OWNER_ID,
        ),
    )
    assert user_run.user_id == SEED_OWNER_ID
    assert user_run.api_key_id is None

    key_run = await service.create_run(
        SEED_PROJECT_ID,
        req,
        context=ExecutionContext(
            actor_type="api_key",
            actor_id=api_key_id,
            project_id=SEED_PROJECT_ID,
            api_key_id=api_key_id,
        ),
    )
    assert key_run.api_key_id == api_key_id
    assert key_run.user_id is None

    with pytest.raises(ForbiddenError) as mismatch:
        await service.create_run(
            SEED_PROJECT_ID,
            req,
            context=ExecutionContext(
                actor_type="api_key",
                actor_id=api_key_id,
                project_id=uuid4(),
                api_key_id=api_key_id,
            ),
        )
    assert mismatch.value.code == "API_KEY_PROJECT_MISMATCH"
