from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.repositories.mock.evaluation_mock_repository import (
    MockEvaluationRepository,
    PayloadExpiredError,
    SEED_EVALUATION_SCHEMA_ID,
    SEED_RUN_IDS,
)
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import MockPromptRepository

PROJECT_A_ID = UUID("77777777-7777-7777-7777-777777777701")


@pytest.mark.asyncio
async def test_seed_data_and_schema_version_are_available():
    repository = MockEvaluationRepository()

    schema = await repository.get_schema(SEED_PROJECT_ID, SEED_EVALUATION_SCHEMA_ID)
    assert schema is not None
    assert schema.latest_version == 1
    v1 = await repository.get_schema_version(SEED_PROJECT_ID, schema.id, 1)
    assert v1 is not None
    assert v1.fields["type"] == "object"
    runs, _ = await repository.list_runs(SEED_PROJECT_ID)
    assert len(runs) == 3


@pytest.mark.asyncio
async def test_schema_listing_supports_cursor_pagination():
    repository = MockEvaluationRepository()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 1, 10, 1, tzinfo=timezone.utc)
    await repository.create_schema(PROJECT_A_ID, "first", {}, created_at=t1)
    await repository.create_schema(PROJECT_A_ID, "second", {}, created_at=t2)

    first, cursor = await repository.list_schemas(PROJECT_A_ID, limit=1)
    second, next_cursor = await repository.list_schemas(
        PROJECT_A_ID, limit=1, cursor=cursor
    )

    assert first[0].name == "first"
    assert second[0].name == "second"
    assert next_cursor is None


@pytest.mark.asyncio
async def test_schema_versions_are_immutable_and_archive_blocks_new_versions():
    repository = MockEvaluationRepository()
    schema = await repository.create_schema(
        PROJECT_A_ID, "quality", {"fields": ["score"]}
    )
    fields = {"fields": ["score", "reason"]}
    version = await repository.create_schema_version(PROJECT_A_ID, schema.id, fields)
    fields["fields"].append("mutated")

    assert version.version == 2
    v2 = await repository.get_schema_version(PROJECT_A_ID, schema.id, 2)
    assert v2 is not None
    assert v2.fields == {"fields": ["score", "reason"]}
    await repository.update_schema(
        PROJECT_A_ID, schema.id, archived_at=datetime.now(timezone.utc)
    )
    with pytest.raises(ValueError):
        await repository.create_schema_version(PROJECT_A_ID, schema.id, {})


@pytest.mark.asyncio
async def test_run_payload_and_scores_are_defensively_copied():
    repository = MockEvaluationRepository()
    scores = {"accuracy": 0.8}
    variables = {"question": "hello"}
    run = await repository.create_run(
        project_id=PROJECT_A_ID,
        prompt_version_id=uuid4(),
        source="playground",
        status="success",
        model="gpt-4.1",
        latency_ms=10,
        eval_scores=scores,
        input_variables=variables,
        raw_output={"answer": "hi"},
    )
    scores["accuracy"] = 0
    variables["question"] = "changed"

    fetched_run = await repository.get_run(PROJECT_A_ID, run.id)
    fetched_payload = await repository.get_run_payload(PROJECT_A_ID, run.id)
    assert fetched_run is not None
    assert fetched_payload is not None
    assert fetched_run.eval_scores == {"accuracy": 0.8}
    assert fetched_payload.input_variables == {"question": "hello"}


@pytest.mark.asyncio
async def test_cursor_pagination_is_stable_and_filters_runs():
    repository = MockEvaluationRepository()
    first, cursor = await repository.list_runs(
        SEED_PROJECT_ID, limit=2, status="success"
    )
    assert len(first) == 1
    assert cursor is None

    first, cursor = await repository.list_runs(SEED_PROJECT_ID, limit=1)
    assert first[0].id == SEED_RUN_IDS[2]
    assert cursor is not None
    second, _ = await repository.list_runs(SEED_PROJECT_ID, limit=1, cursor=cursor)
    assert second[0].id == SEED_RUN_IDS[1]


@pytest.mark.asyncio
async def test_prompt_repository_can_validate_and_filter_by_prompt_name():
    prompts = MockPromptRepository()
    repository = MockEvaluationRepository(prompt_repository=prompts)
    items, _ = await repository.list_runs(SEED_PROJECT_ID, prompt_name="welcome-email")
    assert len(items) == 3
    with pytest.raises(KeyError):
        await repository.create_run(
            project_id=SEED_PROJECT_ID,
            prompt_version_id=uuid4(),
            source="sdk",
            status="success",
            model="gpt-4.1",
            latency_ms=1,
        )


@pytest.mark.asyncio
async def test_payload_retention_distinguishes_expired_payloads_from_unknown_runs():
    created_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    repository = MockEvaluationRepository(payload_retention=timedelta(hours=1))
    run = await repository.create_run(
        project_id=PROJECT_A_ID,
        prompt_version_id=uuid4(),
        source="sdk",
        status="success",
        model="gpt-4.1",
        latency_ms=1,
        created_at=created_at,
    )

    with pytest.raises(PayloadExpiredError):
        await repository.get_run_payload(
            PROJECT_A_ID, run.id, now=created_at + timedelta(hours=1)
        )
    assert (
        await repository.get_run_payload(
            PROJECT_A_ID, UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        )
        is None
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("source", "status"), [("web", "success"), ("sdk", "pending")])
async def test_invalid_run_enums_are_rejected(source: str, status: str):
    repository = MockEvaluationRepository()
    with pytest.raises(ValueError):
        await repository.create_run(
            project_id=PROJECT_A_ID,
            prompt_version_id=uuid4(),
            source=source,
            status=status,
            model="gpt-4.1",
            latency_ms=1,
        )


@pytest.mark.asyncio
async def test_restore_schema_clears_archived_at_and_is_idempotent():
    repository = MockEvaluationRepository()
    schema = await repository.create_schema(
        PROJECT_A_ID, "quality", {"fields": ["score"]}
    )
    await repository.update_schema(
        PROJECT_A_ID, schema.id, archived_at=datetime.now(timezone.utc)
    )

    restored = await repository.restore_schema(PROJECT_A_ID, schema.id)
    assert restored is not None
    assert restored.archived_at is None

    # Restored schema allows creating new versions again
    v2 = await repository.create_schema_version(
        PROJECT_A_ID, schema.id, {"fields": ["score", "tone"]}
    )
    assert v2.version == 2

    # Restoring an already-active schema does not mutate updated_at
    current_schema = await repository.get_schema(PROJECT_A_ID, schema.id)
    assert current_schema is not None
    before_updated_at = current_schema.updated_at
    restored_again = await repository.restore_schema(PROJECT_A_ID, schema.id)
    assert restored_again is not None
    assert restored_again.archived_at is None
    assert restored_again.updated_at == before_updated_at

    # Unknown schema returns None
    assert (
        await repository.restore_schema(
            PROJECT_A_ID, UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
        )
        is None
    )


@pytest.mark.asyncio
async def test_archive_schema_is_idempotent_and_preserves_updated_at():
    repository = MockEvaluationRepository()
    schema = await repository.create_schema(
        PROJECT_A_ID, "quality", {"fields": ["score"]}
    )
    first_archive_time = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

    archived_once = await repository.update_schema(
        PROJECT_A_ID, schema.id, archived_at=first_archive_time
    )
    assert archived_once is not None
    assert archived_once.archived_at == first_archive_time

    archived_twice = await repository.update_schema(
        PROJECT_A_ID, schema.id, archived_at=first_archive_time + timedelta(hours=1)
    )
    assert archived_twice is not None
    assert archived_twice.archived_at == first_archive_time
    assert archived_twice.updated_at == archived_once.updated_at


@pytest.mark.asyncio
async def test_list_runs_and_schemas_reject_naive_datetime_cursor():
    repository = MockEvaluationRepository()
    naive_cursor = repository._encode_cursor(
        datetime(2026, 1, 1, 0, 0), SEED_RUN_IDS[0]
    )

    with pytest.raises(ValueError, match="Invalid pagination cursor."):
        await repository.list_runs(SEED_PROJECT_ID, cursor=naive_cursor)
    with pytest.raises(ValueError, match="Invalid pagination cursor."):
        await repository.list_schemas(SEED_PROJECT_ID, cursor=naive_cursor)
