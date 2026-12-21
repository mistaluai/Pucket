from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.core.dependencies import (
    get_evaluation_repository,
    get_evaluation_service,
)
from app.repositories.mock.evaluation_mock_repository import (
    SEED_EVALUATION_SCHEMA_ID,
    SEED_RUN_IDS,
    MockEvaluationRepository,
)
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    SEED_REVIEWER_V2_ID,
    SEED_WELCOME_V1_ID,
)

PROJ_A_ID = UUID("77777777-7777-7777-7777-777777777720")
OTHER_PROJECT_ID = UUID("77777777-7777-7777-7777-777777777721")
from app.schemas.evaluations import (
    CreateEvaluationSchemaRequest,
    CreateRunRequest,
    UpdateEvaluationSchemaRequest,
)
from app.services.errors import BadRequestError, ConflictError, GoneError, NotFoundError
from app.services.evaluation_service import EvaluationService

from pydantic import ValidationError
from typing import Any, cast


@pytest.fixture()
def prompt_repo() -> MockPromptRepository:
    return MockPromptRepository()


@pytest.fixture()
def eval_repo(prompt_repo: MockPromptRepository) -> MockEvaluationRepository:
    return MockEvaluationRepository(prompt_repository=prompt_repo)


@pytest.fixture()
def evaluation_service(eval_repo: MockEvaluationRepository) -> EvaluationService:
    return EvaluationService(eval_repo)


def test_dependency_injection_shares_same_repository_instance():
    repo = get_evaluation_repository()
    service = get_evaluation_service()

    assert isinstance(service, EvaluationService)
    assert service._repository is repo


# --- Evaluation Schemas ---


@pytest.mark.asyncio
async def test_schema_lifecycle_create_update_and_archive(
    evaluation_service: EvaluationService,
):
    created = await evaluation_service.create_schema(
        project_id=SEED_PROJECT_ID,
        request=CreateEvaluationSchemaRequest(
            name="  tone-check  ",
            fields={"type": "object", "properties": {"tone": {"type": "string"}}},
        ),
    )
    assert created.name == "tone-check"
    assert created.latest_version == 1
    assert created.fields == {
        "type": "object",
        "properties": {"tone": {"type": "string"}},
    }
    assert created.archived_at is None

    # Duplicate name in same project -> ConflictError
    with pytest.raises(ConflictError):
        await evaluation_service.create_schema(
            project_id=SEED_PROJECT_ID,
            request=CreateEvaluationSchemaRequest(name="tone-check", fields={}),
        )

    # Updating fields bumps latest_version internally
    updated = await evaluation_service.update_schema(
        project_id=SEED_PROJECT_ID,
        schema_id=created.id,
        request=UpdateEvaluationSchemaRequest(
            name="tone-check-v2",
            fields={"type": "object", "properties": {"tone": {"type": "number"}}},
        ),
    )
    assert updated.name == "tone-check-v2"
    assert updated.latest_version == 2
    assert updated.fields == {
        "type": "object",
        "properties": {"tone": {"type": "number"}},
    }

    # Archiving soft-deletes and blocks further updates
    archived = await evaluation_service.archive_schema(SEED_PROJECT_ID, created.id)
    assert archived.status == "archived"
    assert archived.schema_id == created.id

    with pytest.raises(ConflictError):
        await evaluation_service.update_schema(
            project_id=SEED_PROJECT_ID,
            schema_id=created.id,
            request=UpdateEvaluationSchemaRequest(name="blocked"),
        )


@pytest.mark.asyncio
async def test_update_schema_duplicate_name_does_not_create_orphan_version(
    evaluation_service: EvaluationService,
):
    first = await evaluation_service.create_schema(
        project_id=PROJ_A_ID,
        request=CreateEvaluationSchemaRequest(name="first", fields={"v": 1}),
    )
    second = await evaluation_service.create_schema(
        project_id=PROJ_A_ID,
        request=CreateEvaluationSchemaRequest(name="second", fields={"v": 1}),
    )

    with pytest.raises(ConflictError):
        await evaluation_service.update_schema(
            project_id=PROJ_A_ID,
            schema_id=second.id,
            request=UpdateEvaluationSchemaRequest(name=first.name, fields={"v": 2}),
        )

    unchanged = await evaluation_service.get_schema(PROJ_A_ID, second.id)
    assert unchanged.name == "second"
    assert unchanged.latest_version == 1
    assert unchanged.fields == {"v": 1}


@pytest.mark.asyncio
async def test_schema_cross_project_isolation_raises_not_found(
    evaluation_service: EvaluationService,
):
    with pytest.raises(NotFoundError):
        await evaluation_service.get_schema(OTHER_PROJECT_ID, SEED_EVALUATION_SCHEMA_ID)

    with pytest.raises(NotFoundError):
        await evaluation_service.archive_schema(
            OTHER_PROJECT_ID, SEED_EVALUATION_SCHEMA_ID
        )


# --- Runs & Payloads ---


@pytest.mark.asyncio
async def test_create_get_and_filter_runs(evaluation_service: EvaluationService):
    created = await evaluation_service.create_run(
        project_id=SEED_PROJECT_ID,
        request=CreateRunRequest(
            prompt_version_id=SEED_REVIEWER_V2_ID,
            source="playground",
            status="success",
            model="gpt-4.1",
            latency_ms=450,
            input_tokens=100,
            output_tokens=200,
            cost_micros=1500,
            evaluation_schema_id=SEED_EVALUATION_SCHEMA_ID,
            eval_scores={"accuracy": 0.95},
            input_variables={"diff": "+print('hi')"},
            raw_output={"review": "Looks good"},
        ),
    )
    assert created.evaluation_schema_version == 1
    assert created.eval_scores == {"accuracy": 0.95}

    fetched = await evaluation_service.get_run(SEED_PROJECT_ID, created.id)
    assert fetched.id == created.id

    payload = await evaluation_service.get_run_payload(SEED_PROJECT_ID, created.id)
    assert payload.input_variables == {"diff": "+print('hi')"}
    assert payload.raw_output == {"review": "Looks good"}

    filtered = await evaluation_service.list_runs(
        SEED_PROJECT_ID,
        prompt_name="code-reviewer",
        source="playground",
    )
    assert [run.id for run in filtered.items] == [created.id]


@pytest.mark.asyncio
async def test_create_run_rejects_archived_or_foreign_schema_and_missing_prompt_version(
    evaluation_service: EvaluationService,
):
    # Missing prompt version -> NotFoundError
    with pytest.raises(NotFoundError):
        await evaluation_service.create_run(
            project_id=SEED_PROJECT_ID,
            request=CreateRunRequest(
                prompt_version_id=uuid4(),
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=10,
            ),
        )

    # Schema from another project -> NotFoundError
    foreign_schema = await evaluation_service.create_schema(
        project_id=OTHER_PROJECT_ID,
        request=CreateEvaluationSchemaRequest(name="foreign", fields={}),
    )
    with pytest.raises(NotFoundError):
        await evaluation_service.create_run(
            project_id=SEED_PROJECT_ID,
            request=CreateRunRequest(
                prompt_version_id=SEED_WELCOME_V1_ID,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=10,
                evaluation_schema_id=foreign_schema.id,
            ),
        )

    # Archived schema -> ConflictError
    await evaluation_service.archive_schema(SEED_PROJECT_ID, SEED_EVALUATION_SCHEMA_ID)
    with pytest.raises(ConflictError):
        await evaluation_service.create_run(
            project_id=SEED_PROJECT_ID,
            request=CreateRunRequest(
                prompt_version_id=SEED_WELCOME_V1_ID,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=10,
                evaluation_schema_id=SEED_EVALUATION_SCHEMA_ID,
            ),
        )


@pytest.mark.asyncio
async def test_malformed_cursor_raises_bad_request(
    evaluation_service: EvaluationService,
):
    with pytest.raises(BadRequestError):
        await evaluation_service.list_schemas(SEED_PROJECT_ID, cursor="not-valid-b64!")

    with pytest.raises(BadRequestError):
        await evaluation_service.list_runs(SEED_PROJECT_ID, cursor="not-valid-b64!")


@pytest.mark.asyncio
async def test_run_cross_project_isolation_and_expired_payload_raises_gone(
    prompt_repo: MockPromptRepository,
):
    repo = MockEvaluationRepository(
        payload_retention=timedelta(hours=1),
        prompt_repository=prompt_repo,
    )
    service = EvaluationService(repo)

    expired_run = repo.create_run(
        project_id=SEED_PROJECT_ID,
        prompt_version_id=SEED_WELCOME_V1_ID,
        source="sdk",
        status="success",
        model="gpt-4.1",
        latency_ms=50,
        created_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
    )

    # Another project gets 404 (cannot probe expired payloads across projects)
    with pytest.raises(NotFoundError):
        await service.get_run_payload(OTHER_PROJECT_ID, expired_run.id)

    # Same project gets GoneError (410)
    with pytest.raises(GoneError):
        await service.get_run_payload(SEED_PROJECT_ID, expired_run.id)

    # Unknown run gets NotFoundError
    with pytest.raises(NotFoundError):
        await service.get_run(
            SEED_PROJECT_ID, UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        )

    with pytest.raises(NotFoundError):
        await service.get_run(OTHER_PROJECT_ID, SEED_RUN_IDS[0])


@pytest.mark.asyncio
async def test_direct_service_calls_validate_identifiers_and_pagination(
    evaluation_service: EvaluationService,
):
    with pytest.raises(BadRequestError):
        await evaluation_service.get_schema(SEED_PROJECT_ID, cast(Any, "not-a-uuid"))

    with pytest.raises(BadRequestError):
        await evaluation_service.get_run(SEED_PROJECT_ID, cast(Any, "not-a-uuid"))
    with pytest.raises(BadRequestError):
        await evaluation_service.list_schemas(SEED_PROJECT_ID, limit=0)

    with pytest.raises(BadRequestError):
        await evaluation_service.list_runs(SEED_PROJECT_ID, limit=101)

    with pytest.raises(BadRequestError):
        await evaluation_service.list_runs(SEED_PROJECT_ID, status=cast(Any, "pending"))


@pytest.mark.asyncio
async def test_run_schema_version_and_score_validation(
    evaluation_service: EvaluationService,
):
    with pytest.raises(BadRequestError):
        EvaluationService._validate_schema_version(0)

    with pytest.raises(BadRequestError):
        EvaluationService._validate_schema_version(True)

    with pytest.raises(NotFoundError):
        await evaluation_service.create_run(
            SEED_PROJECT_ID,
            CreateRunRequest(
                prompt_version_id=SEED_WELCOME_V1_ID,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=10,
                evaluation_schema_id=SEED_EVALUATION_SCHEMA_ID,
                evaluation_schema_version=99,
            ),
        )

    with pytest.raises(ValidationError):
        CreateRunRequest(
            prompt_version_id=SEED_WELCOME_V1_ID,
            source="sdk",
            status="success",
            model="gpt-4.1",
            latency_ms=10,
            evaluation_schema_id=SEED_EVALUATION_SCHEMA_ID,
            eval_scores={"": 0.5},
        )

    with pytest.raises(ValidationError):
        CreateRunRequest(
            prompt_version_id=SEED_WELCOME_V1_ID,
            source="sdk",
            status="success",
            model="gpt-4.1",
            latency_ms=10,
            error_code="UNEXPECTED",
        )


@pytest.mark.asyncio
async def test_run_schema_filter_requires_schema_ownership(
    evaluation_service: EvaluationService,
):
    foreign_schema = await evaluation_service.create_schema(
        project_id=OTHER_PROJECT_ID,
        request=CreateEvaluationSchemaRequest(name="foreign-filter", fields={}),
    )

    with pytest.raises(NotFoundError):
        await evaluation_service.list_runs(
            SEED_PROJECT_ID,
            evaluation_schema_id=foreign_schema.id,
        )


@pytest.mark.asyncio
async def test_schema_repository_failures_are_translated(
    evaluation_service: EvaluationService,
    monkeypatch: pytest.MonkeyPatch,
):
    def fail_archive(*args, **kwargs):
        raise ValueError("archive state conflict")

    def fail_restore(*args, **kwargs):
        raise KeyError("schema disappeared")

    monkeypatch.setattr(evaluation_service._repository, "update_schema", fail_archive)
    with pytest.raises(ConflictError, match="archive state conflict"):
        await evaluation_service.archive_schema(
            SEED_PROJECT_ID, SEED_EVALUATION_SCHEMA_ID
        )

    monkeypatch.setattr(evaluation_service._repository, "restore_schema", fail_restore)
    with pytest.raises(NotFoundError, match="not found"):
        await evaluation_service.restore_schema(
            SEED_PROJECT_ID, SEED_EVALUATION_SCHEMA_ID
        )


@pytest.mark.asyncio
async def test_restore_schema_re_enables_updates_and_runs_and_enforces_isolation(
    evaluation_service: EvaluationService,
):
    created = await evaluation_service.create_schema(
        project_id=SEED_PROJECT_ID,
        request=CreateEvaluationSchemaRequest(
            name="restorable-schema",
            fields={"type": "object"},
        ),
    )

    # Archive blocks updates and new runs
    await evaluation_service.archive_schema(SEED_PROJECT_ID, created.id)
    with pytest.raises(ConflictError):
        await evaluation_service.update_schema(
            project_id=SEED_PROJECT_ID,
            schema_id=created.id,
            request=UpdateEvaluationSchemaRequest(name="blocked-name"),
        )
    with pytest.raises(ConflictError):
        await evaluation_service.create_run(
            project_id=SEED_PROJECT_ID,
            request=CreateRunRequest(
                prompt_version_id=SEED_WELCOME_V1_ID,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=25,
                evaluation_schema_id=created.id,
            ),
        )

    # Cross-project restore is rejected with NotFoundError
    with pytest.raises(NotFoundError):
        await evaluation_service.restore_schema(OTHER_PROJECT_ID, created.id)

    # Restore clears archived_at and preserves fields
    restored = await evaluation_service.restore_schema(SEED_PROJECT_ID, created.id)
    assert restored.id == created.id
    assert restored.archived_at is None
    assert restored.fields == {"type": "object"}

    # Re-calling restore on an active schema is idempotent
    restored_again = await evaluation_service.restore_schema(
        SEED_PROJECT_ID, created.id
    )
    assert restored_again.archived_at is None

    # Updates and new runs succeed again
    updated = await evaluation_service.update_schema(
        project_id=SEED_PROJECT_ID,
        schema_id=created.id,
        request=UpdateEvaluationSchemaRequest(name="restored-schema-renamed"),
    )
    assert updated.name == "restored-schema-renamed"

    run = await evaluation_service.create_run(
        project_id=SEED_PROJECT_ID,
        request=CreateRunRequest(
            prompt_version_id=SEED_WELCOME_V1_ID,
            source="sdk",
            status="success",
            model="gpt-4.1",
            latency_ms=25,
            evaluation_schema_id=created.id,
        ),
    )
    assert run.evaluation_schema_id == created.id

    # Unknown schema raises NotFoundError
    with pytest.raises(NotFoundError):
        await evaluation_service.restore_schema(
            SEED_PROJECT_ID, UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        )


@pytest.mark.asyncio
async def test_list_runs_preserves_stripped_string_filters(
    evaluation_service: EvaluationService,
):
    result = await evaluation_service.list_runs(
        SEED_PROJECT_ID,
        prompt_name="  welcome-email  ",
        prompt_version_id=SEED_WELCOME_V1_ID,
        model="  gpt-4.1  ",
    )
    assert [run.id for run in result.items] == list(reversed(SEED_RUN_IDS))
