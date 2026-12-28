from datetime import datetime, timedelta, timezone
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from pydantic import ValidationError
import pytest

from app.core.dependencies import (
    get_evaluation_repository,
    get_evaluation_service,
    get_unit_of_work,
)
from app.repositories.mock.evaluation_mock_repository import (
    MockEvaluationRepository,
    SEED_EVALUATION_SCHEMA_ID,
    SEED_RUN_IDS,
)
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    SEED_REVIEWER_V2_ID,
    SEED_WELCOME_V1_ID,
)
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.evaluations import (
    CreateEvaluationSchemaRequest,
    CreateRunRequest,
    UpdateEvaluationSchemaRequest,
)
from app.services.errors import BadRequestError, ConflictError, GoneError, NotFoundError
from app.services.evaluation_service import EvaluationService
from app.core.config import Settings

PROJ_A_ID = UUID("77777777-7777-7777-7777-777777777720")
OTHER_PROJECT_ID = UUID("77777777-7777-7777-7777-777777777721")


class FakeClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


@pytest.fixture()
def prompt_repo() -> MockPromptRepository:
    return MockPromptRepository()


@pytest.fixture()
def eval_repo(prompt_repo: MockPromptRepository) -> MockEvaluationRepository:
    return MockEvaluationRepository(prompt_repository=prompt_repo)


@pytest.fixture()
def evaluation_service(
    prompt_repo: MockPromptRepository,
    eval_repo: MockEvaluationRepository,
) -> EvaluationService:
    return EvaluationService(MockUnitOfWork(prompts=prompt_repo, evaluations=eval_repo))


def test_dependency_injection_wires_per_request_uow_and_shared_clock():
    repo = get_evaluation_repository()
    uow_a = get_unit_of_work()
    uow_b = get_unit_of_work()
    settings = Settings(payload_retention_days=14)
    svc_a = get_evaluation_service(uow=uow_a, settings=settings)
    svc_b = get_evaluation_service(uow=uow_b, settings=settings)

    assert isinstance(svc_a, EvaluationService)
    assert isinstance(svc_b, EvaluationService)
    assert uow_a is not uow_b
    assert svc_a._uow is uow_a
    assert svc_b._uow is uow_b
    assert svc_a._uow.evaluations is repo
    assert svc_b._uow.evaluations is repo
    assert svc_a._clock is svc_b._clock
    assert svc_a._payload_retention == timedelta(days=14)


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
async def test_create_schema_does_not_requery_schema_version(
    monkeypatch: pytest.MonkeyPatch,
    eval_repo: MockEvaluationRepository,
    evaluation_service: EvaluationService,
):
    get_version_spy = AsyncMock(wraps=eval_repo.get_schema_version)
    monkeypatch.setattr(eval_repo, "get_schema_version", get_version_spy)

    created = await evaluation_service.create_schema(
        project_id=PROJ_A_ID,
        request=CreateEvaluationSchemaRequest(
            name="no-requery",
            fields={"type": "object", "properties": {"score": {"type": "number"}}},
        ),
    )

    assert created.fields == {
        "type": "object",
        "properties": {"score": {"type": "number"}},
    }
    get_version_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_schema_skips_version_bump_on_identical_fields_and_distinguishes_bool(
    monkeypatch: pytest.MonkeyPatch,
    eval_repo: MockEvaluationRepository,
    evaluation_service: EvaluationService,
):
    created = await evaluation_service.create_schema(
        project_id=PROJ_A_ID,
        request=CreateEvaluationSchemaRequest(
            name="stable-schema",
            fields={"flag": 1, "nested": {"active": False}},
        ),
    )

    create_version_spy = AsyncMock(wraps=eval_repo.create_schema_version)
    get_schema_spy = AsyncMock(wraps=eval_repo.get_schema)
    monkeypatch.setattr(eval_repo, "create_schema_version", create_version_spy)
    monkeypatch.setattr(eval_repo, "get_schema", get_schema_spy)

    # Identical fields should NOT bump latest_version
    unchanged = await evaluation_service.update_schema(
        project_id=PROJ_A_ID,
        schema_id=created.id,
        request=UpdateEvaluationSchemaRequest(
            fields={"flag": 1, "nested": {"active": False}},
        ),
    )
    assert unchanged.latest_version == 1
    assert unchanged.updated_at == created.updated_at
    create_version_spy.assert_not_awaited()
    get_schema_spy.assert_awaited_once()

    # Distinguishing bool from int (1 -> True) MUST create a new version
    bumped = await evaluation_service.update_schema(
        project_id=PROJ_A_ID,
        schema_id=created.id,
        request=UpdateEvaluationSchemaRequest(
            fields={"flag": True, "nested": {"active": False}},
        ),
    )
    assert bumped.latest_version == 2
    assert bumped.fields == {"flag": True, "nested": {"active": False}}
    create_version_spy.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_schemas_batches_latest_versions_in_single_call(
    monkeypatch: pytest.MonkeyPatch,
    eval_repo: MockEvaluationRepository,
    evaluation_service: EvaluationService,
):
    await evaluation_service.create_schema(
        project_id=PROJ_A_ID,
        request=CreateEvaluationSchemaRequest(name="first", fields={"v": 1}),
    )
    await evaluation_service.create_schema(
        project_id=PROJ_A_ID,
        request=CreateEvaluationSchemaRequest(name="second", fields={"v": 2}),
    )

    batch_spy = AsyncMock(wraps=eval_repo.get_latest_schema_versions)
    single_spy = AsyncMock(wraps=eval_repo.get_schema_version)
    monkeypatch.setattr(eval_repo, "get_latest_schema_versions", batch_spy)
    monkeypatch.setattr(eval_repo, "get_schema_version", single_spy)

    result = await evaluation_service.list_schemas(PROJ_A_ID)

    assert [item.name for item in result.items] == ["first", "second"]
    assert [item.fields for item in result.items] == [{"v": 1}, {"v": 2}]
    batch_spy.assert_awaited_once()
    single_spy.assert_not_awaited()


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
async def test_update_schema_rolls_back_rename_when_version_creation_fails(
    monkeypatch: pytest.MonkeyPatch,
    eval_repo: MockEvaluationRepository,
    evaluation_service: EvaluationService,
):
    created = await evaluation_service.create_schema(
        project_id=PROJ_A_ID,
        request=CreateEvaluationSchemaRequest(name="atomic-schema", fields={"v": 1}),
    )
    monkeypatch.setattr(
        eval_repo,
        "create_schema_version",
        AsyncMock(side_effect=RuntimeError("version write failed")),
    )

    with pytest.raises(RuntimeError, match="version write failed"):
        await evaluation_service.update_schema(
            project_id=PROJ_A_ID,
            schema_id=created.id,
            request=UpdateEvaluationSchemaRequest(name="renamed", fields={"v": 2}),
        )

    persisted = await evaluation_service.get_schema(PROJ_A_ID, created.id)
    assert persisted.name == "atomic-schema"
    assert persisted.latest_version == 1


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
async def test_create_run_verifies_prompt_version_via_uow_and_pins_schema_version(
    monkeypatch: pytest.MonkeyPatch,
):
    prompt_repo = MockPromptRepository()
    # Explicitly pass prompt_repository=None to prove EvaluationService enforces ownership via uow.prompts
    eval_repo = MockEvaluationRepository(prompt_repository=None)
    service = EvaluationService(
        MockUnitOfWork(prompts=prompt_repo, evaluations=eval_repo)
    )

    # Bump seeded schema to v2 so pinning is visibly distinct from v1
    await service.update_schema(
        project_id=SEED_PROJECT_ID,
        schema_id=SEED_EVALUATION_SCHEMA_ID,
        request=UpdateEvaluationSchemaRequest(fields={"type": "object", "v": 2}),
    )

    # Cross-project prompt_version_id -> clean NotFoundError without KeyError quotes
    with pytest.raises(NotFoundError) as exc_info:
        await service.create_run(
            project_id=OTHER_PROJECT_ID,
            request=CreateRunRequest(
                prompt_version_id=SEED_WELCOME_V1_ID,
                source="sdk",
                status="success",
                model="gpt-4.1",
                latency_ms=10,
            ),
        )
    assert not str(exc_info.value).startswith("'")

    # Omitting evaluation_schema_version pins schema.latest_version explicitly before repo write
    create_run_spy = AsyncMock(wraps=eval_repo.create_run)
    monkeypatch.setattr(eval_repo, "create_run", create_run_spy)

    run = await service.create_run(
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

    assert run.evaluation_schema_version == 2
    create_run_spy.assert_awaited_once()
    assert create_run_spy.await_args is not None
    assert create_run_spy.await_args.kwargs["evaluation_schema_version"] == 2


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
async def test_run_cross_project_isolation_and_service_owned_payload_retention(
    monkeypatch: pytest.MonkeyPatch,
    prompt_repo: MockPromptRepository,
):
    created_at = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    clock = FakeClock(created_at + timedelta(minutes=59))
    repo = MockEvaluationRepository(prompt_repository=prompt_repo)
    service = EvaluationService(
        MockUnitOfWork(prompts=prompt_repo, evaluations=repo),
        clock=clock,
        payload_retention=timedelta(hours=1),
    )

    run = await repo.create_run(
        project_id=SEED_PROJECT_ID,
        prompt_version_id=SEED_WELCOME_V1_ID,
        source="sdk",
        status="success",
        model="gpt-4.1",
        latency_ms=50,
        input_variables={"k": "v"},
        created_at=created_at,
    )

    # Before retention expires -> payload is returned
    payload = await service.get_run_payload(SEED_PROJECT_ID, run.id)
    assert payload.input_variables == {"k": "v"}

    # Advance clock to exact retention boundary
    clock.current = created_at + timedelta(hours=1)
    get_payload_spy = AsyncMock(wraps=repo.get_run_payload)
    monkeypatch.setattr(repo, "get_run_payload", get_payload_spy)

    # Another project gets 404 (cannot probe expired payloads across projects)
    with pytest.raises(NotFoundError):
        await service.get_run_payload(OTHER_PROJECT_ID, run.id)

    # Same project gets GoneError (410) without fetching payload body from repo
    with pytest.raises(GoneError):
        await service.get_run_payload(SEED_PROJECT_ID, run.id)
    get_payload_spy.assert_not_awaited()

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

    from app.models.constants import PG_INTEGER_MAX

    with pytest.raises(BadRequestError):
        EvaluationService._validate_schema_version(PG_INTEGER_MAX + 1)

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
async def test_schema_repository_unexpected_errors_propagate_and_none_maps_to_not_found(
    eval_repo: MockEvaluationRepository,
    evaluation_service: EvaluationService,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        eval_repo,
        "update_schema",
        AsyncMock(side_effect=ValueError("unexpected repo bug")),
    )
    with pytest.raises(ValueError, match="unexpected repo bug"):
        await evaluation_service.archive_schema(
            SEED_PROJECT_ID, SEED_EVALUATION_SCHEMA_ID
        )

    monkeypatch.setattr(
        eval_repo,
        "restore_schema",
        AsyncMock(return_value=None),
    )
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
