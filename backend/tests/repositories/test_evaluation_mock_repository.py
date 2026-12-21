from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.repositories.mock.evaluation_mock_repository import (
    PayloadExpiredError,
    SEED_EVALUATION_SCHEMA_ID,
    SEED_RUN_IDS,
    MockEvaluationRepository,
)
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID

PROJECT_A_ID = UUID("77777777-7777-7777-7777-777777777701")


def test_seed_data_and_schema_version_are_available():
    repository = MockEvaluationRepository()

    schema = repository.get_schema(SEED_EVALUATION_SCHEMA_ID)
    assert schema is not None
    assert schema.latest_version == 1
    v1 = repository.get_schema_version(schema.id, 1)
    assert v1 is not None
    assert v1.fields["type"] == "object"
    assert len(repository.list_runs(SEED_PROJECT_ID)[0]) == 3


def test_schema_listing_supports_cursor_pagination():
    repository = MockEvaluationRepository()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 1, 10, 1, tzinfo=timezone.utc)
    repository.create_schema(PROJECT_A_ID, "first", {}, created_at=t1)
    repository.create_schema(PROJECT_A_ID, "second", {}, created_at=t2)

    first, cursor = repository.list_schemas(PROJECT_A_ID, limit=1)
    second, next_cursor = repository.list_schemas(PROJECT_A_ID, limit=1, cursor=cursor)

    assert first[0].name == "first"
    assert second[0].name == "second"
    assert next_cursor is None


def test_schema_versions_are_immutable_and_archive_blocks_new_versions():
    repository = MockEvaluationRepository()
    schema = repository.create_schema(PROJECT_A_ID, "quality", {"fields": ["score"]})
    fields = {"fields": ["score", "reason"]}
    version = repository.create_schema_version(schema.id, fields)
    fields["fields"].append("mutated")

    assert version.version == 2
    v2 = repository.get_schema_version(schema.id, 2)
    assert v2 is not None
    assert v2.fields == {"fields": ["score", "reason"]}
    repository.update_schema(schema.id, archived_at=datetime.now(timezone.utc))
    with pytest.raises(ValueError):
        repository.create_schema_version(schema.id, {})


def test_run_payload_and_scores_are_defensively_copied():
    repository = MockEvaluationRepository()
    scores = {"accuracy": 0.8}
    variables = {"question": "hello"}
    run = repository.create_run(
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

    fetched_run = repository.get_run(run.id)
    fetched_payload = repository.get_run_payload(run.id)
    assert fetched_run is not None
    assert fetched_payload is not None
    assert fetched_run.eval_scores == {"accuracy": 0.8}
    assert fetched_payload.input_variables == {"question": "hello"}


def test_cursor_pagination_is_stable_and_filters_runs():
    repository = MockEvaluationRepository()
    first, cursor = repository.list_runs(SEED_PROJECT_ID, limit=2, status="success")
    assert len(first) == 1
    assert cursor is None

    first, cursor = repository.list_runs(SEED_PROJECT_ID, limit=1)
    assert first[0].id == SEED_RUN_IDS[2]
    assert cursor is not None
    second, _ = repository.list_runs(SEED_PROJECT_ID, limit=1, cursor=cursor)
    assert second[0].id == SEED_RUN_IDS[1]


def test_prompt_repository_can_validate_and_filter_by_prompt_name():
    from app.repositories.mock.prompt_mock_repository import MockPromptRepository

    prompts = MockPromptRepository()
    repository = MockEvaluationRepository(prompt_repository=prompts)
    items, _ = repository.list_runs(SEED_PROJECT_ID, prompt_name="welcome-email")
    assert len(items) == 3
    with pytest.raises(KeyError):
        repository.create_run(
            project_id=SEED_PROJECT_ID,
            prompt_version_id=uuid4(),
            source="sdk",
            status="success",
            model="gpt-4.1",
            latency_ms=1,
        )


def test_payload_retention_distinguishes_expired_payloads_from_unknown_runs():
    created_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    repository = MockEvaluationRepository(payload_retention=timedelta(hours=1))
    run = repository.create_run(
        project_id=PROJECT_A_ID,
        prompt_version_id=uuid4(),
        source="sdk",
        status="success",
        model="gpt-4.1",
        latency_ms=1,
        created_at=created_at,
    )

    with pytest.raises(PayloadExpiredError):
        repository.get_run_payload(run.id, now=created_at + timedelta(hours=1))
    assert (
        repository.get_run_payload(UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")) is None
    )


@pytest.mark.parametrize("field,value", [("source", "web"), ("status", "pending")])
def test_invalid_run_enums_are_rejected(field, value):
    repository = MockEvaluationRepository()
    kwargs = {
        "project_id": PROJECT_A_ID,
        "prompt_version_id": uuid4(),
        "source": "sdk",
        "status": "success",
        "model": "gpt-4.1",
        "latency_ms": 1,
    }
    kwargs[field] = value
    with pytest.raises(ValueError):
        repository.create_run(**kwargs)


def test_restore_schema_clears_archived_at_and_is_idempotent():
    repository = MockEvaluationRepository()
    schema = repository.create_schema(PROJECT_A_ID, "quality", {"fields": ["score"]})
    repository.update_schema(schema.id, archived_at=datetime.now(timezone.utc))

    restored = repository.restore_schema(schema.id)
    assert restored is not None
    assert restored.archived_at is None

    # Restored schema allows creating new versions again
    v2 = repository.create_schema_version(schema.id, {"fields": ["score", "tone"]})
    assert v2.version == 2

    # Restoring an already-active schema does not mutate updated_at
    current_schema = repository.get_schema(schema.id)
    assert current_schema is not None
    before_updated_at = current_schema.updated_at
    restored_again = repository.restore_schema(schema.id)
    assert restored_again is not None
    assert restored_again.archived_at is None
    assert restored_again.updated_at == before_updated_at

    # Unknown schema returns None
    assert (
        repository.restore_schema(UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")) is None
    )


def test_archive_schema_is_idempotent_and_preserves_updated_at():
    repository = MockEvaluationRepository()
    schema = repository.create_schema(PROJECT_A_ID, "quality", {"fields": ["score"]})
    first_archive_time = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

    archived_once = repository.update_schema(schema.id, archived_at=first_archive_time)
    assert archived_once is not None
    assert archived_once.archived_at == first_archive_time

    archived_twice = repository.update_schema(
        schema.id, archived_at=first_archive_time + timedelta(hours=1)
    )
    assert archived_twice is not None
    assert archived_twice.archived_at == first_archive_time
    assert archived_twice.updated_at == archived_once.updated_at


def test_list_runs_and_schemas_reject_naive_datetime_cursor():
    repository = MockEvaluationRepository()
    naive_cursor = repository._encode_cursor(
        datetime(2026, 1, 1, 0, 0), SEED_RUN_IDS[0]
    )

    with pytest.raises(ValueError, match="Invalid pagination cursor."):
        repository.list_runs(SEED_PROJECT_ID, cursor=naive_cursor)
    with pytest.raises(ValueError, match="Invalid pagination cursor."):
        repository.list_schemas(SEED_PROJECT_ID, cursor=naive_cursor)
