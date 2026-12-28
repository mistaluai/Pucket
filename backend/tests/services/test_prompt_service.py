from datetime import datetime, timedelta, timezone
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.constants import MAX_PROMPT_LABELS
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    DuplicatePromptError,
    MockPromptRepository,
)
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.prompt_service import PromptService
from app.repositories.mock.experiment_mock_repository import MockExperimentRepository

PROJECT_A_ID = UUID("77777777-7777-7777-7777-777777777701")


@pytest.fixture()
def service() -> PromptService:
    prompts = MockPromptRepository()
    return PromptService(
        MockUnitOfWork(prompts=prompts, experiments=MockExperimentRepository(prompts))
    )


@pytest.mark.asyncio
async def test_create_validates_and_deduplicates_labels(service: PromptService):
    response = await service.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="summary-prompt",
        template="Summarize {{text}}",
        created_by=SEED_OWNER_ID,
        labels=["staging", "production", "staging"],
    )

    assert response.labels == {"production": 1, "staging": 1}
    assert response.versions[0].version == 1


@pytest.mark.asyncio
async def test_invalid_create_does_not_mutate_repository(service: PromptService):
    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="invalid_name",
            template="Hello",
            created_by=SEED_OWNER_ID,
        )

    listed = await service.list_prompts(PROJECT_A_ID)
    assert listed.pagination.total_items == 0


@pytest.mark.asyncio
async def test_direct_service_pagination_is_validated(service: PromptService):
    with pytest.raises(BadRequestError):
        await service.list_prompts(PROJECT_A_ID, page=0)

    with pytest.raises(BadRequestError):
        await service.list_prompts(PROJECT_A_ID, page_size=101)


@pytest.mark.asyncio
async def test_archive_missing_prompt_is_not_found(service: PromptService):
    with pytest.raises(NotFoundError):
        await service.archive_prompt(PROJECT_A_ID, "missing-prompt")


@pytest.mark.asyncio
async def test_duplicate_prompt_is_a_conflict(service: PromptService):
    await service.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="duplicate-prompt",
        template="Hello",
        created_by=SEED_OWNER_ID,
    )

    with pytest.raises(ConflictError):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="duplicate-prompt",
            template="Hello again",
            created_by=SEED_OWNER_ID,
        )


@pytest.mark.asyncio
async def test_slug_over_max_length_is_rejected_without_mutating_repo(
    service: PromptService,
):
    too_long = "a" * 101

    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name=too_long,
            template="Hello",
            created_by=SEED_OWNER_ID,
        )

    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="valid-name",
            template="Hello",
            created_by=SEED_OWNER_ID,
            labels=[too_long],
        )

    with pytest.raises(BadRequestError):
        await service.archive_prompt(PROJECT_A_ID, too_long)

    listed = await service.list_prompts(PROJECT_A_ID)
    assert listed.pagination.total_items == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("page", "page_size"),
    [
        (True, 10),
        (False, 10),
        (1, True),
        (1, False),
        ("1", 10),
        (1, "10"),
    ],
)
async def test_list_prompts_rejects_bool_and_non_int_pagination(
    service: PromptService, page: Any, page_size: Any
):
    with pytest.raises(BadRequestError):
        await service.list_prompts(PROJECT_A_ID, page=page, page_size=page_size)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "   ", "not-a-uuid"])
async def test_blank_project_id_and_created_by_are_rejected(
    service: PromptService, bad_id: str
):
    invalid_uuid = cast(Any, bad_id)
    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id=invalid_uuid,
            name="valid-name",
            template="Hello",
            created_by=SEED_OWNER_ID,
        )

    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="valid-name",
            template="Hello",
            created_by=invalid_uuid,
        )

    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="valid-name",
            template="Hello",
            created_by=SEED_OWNER_ID,
            created_by_type=cast(Any, "invalid-actor"),
        )

    with pytest.raises(BadRequestError):
        await service.list_prompts(invalid_uuid)

    with pytest.raises(BadRequestError):
        await service.archive_prompt(invalid_uuid, "valid-name")

    listed = await service.list_prompts(PROJECT_A_ID)
    assert listed.pagination.total_items == 0


@pytest.mark.asyncio
async def test_template_rejects_whitespace_only_and_preserves_surrounding_spaces(
    service: PromptService,
):
    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="blank-template",
            template="   \n\t  ",
            created_by=SEED_OWNER_ID,
        )

    created = await service.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="spaced-template",
        template="  Hello {{name}}  ",
        created_by=SEED_OWNER_ID,
    )
    assert created.versions[0].template == "  Hello {{name}}  "


@pytest.mark.asyncio
async def test_archive_prompt_checks_active_labels_in_single_repo_call(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    svc = PromptService(
        MockUnitOfWork(prompts=repo, experiments=MockExperimentRepository(repo))
    )

    await svc.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="labeled-prompt",
        template="Hello",
        created_by=SEED_OWNER_ID,
        labels=["production"],
    )

    get_labels_spy = AsyncMock(wraps=repo.get_labels_for_prompt)
    archive_spy = AsyncMock(wraps=repo.archive_prompt)
    monkeypatch.setattr(repo, "get_labels_for_prompt", get_labels_spy)
    monkeypatch.setattr(repo, "archive_prompt", archive_spy)

    with pytest.raises(ConflictError, match="production"):
        await svc.archive_prompt(PROJECT_A_ID, "labeled-prompt")

    get_labels_spy.assert_awaited_once_with(PROJECT_A_ID, "labeled-prompt")
    archive_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_prompt_does_not_requery_labels_after_upsert(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    get_labels_spy = AsyncMock(wraps=repo.get_labels_for_prompt)
    monkeypatch.setattr(repo, "get_labels_for_prompt", get_labels_spy)
    svc = PromptService(MockUnitOfWork(prompts=repo))

    response = await svc.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="no-requery",
        template="Hello",
        created_by=SEED_OWNER_ID,
        labels=["staging", "production"],
    )

    assert response.labels == {"production": 1, "staging": 1}
    get_labels_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_prompts_fetches_labels_in_single_batched_call(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    batched_spy = AsyncMock(wraps=repo.get_labels_for_prompts)
    per_prompt_spy = AsyncMock(wraps=repo.get_labels_for_prompt)
    monkeypatch.setattr(repo, "get_labels_for_prompts", batched_spy)
    monkeypatch.setattr(repo, "get_labels_for_prompt", per_prompt_spy)
    svc = PromptService(MockUnitOfWork(prompts=repo))

    result = await svc.list_prompts(SEED_PROJECT_ID)

    assert [item.name for item in result.items] == [
        "staging-bot",
        "draft-classifier",
        "code-reviewer",
        "welcome-email",
    ]
    assert {item.name: item.labels for item in result.items} == {
        "staging-bot": {"staging": 1},
        "draft-classifier": {},
        "code-reviewer": {},
        "welcome-email": {"production": 1},
    }
    batched_spy.assert_awaited_once()
    per_prompt_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_prompt_with_v1_rolls_back_when_version_creation_fails(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    monkeypatch.setattr(
        repo,
        "create_prompt_version",
        AsyncMock(side_effect=RuntimeError("db write failed")),
    )
    svc = PromptService(MockUnitOfWork(prompts=repo))

    with pytest.raises(RuntimeError, match="db write failed"):
        await svc.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="rolled-back-prompt",
            template="Hello",
            created_by=SEED_OWNER_ID,
        )

    assert await repo.get_prompt(PROJECT_A_ID, "rolled-back-prompt") is None


class FakeClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


@pytest.mark.asyncio
async def test_prompt_service_uses_injected_clock_for_create_and_archive():
    created_time = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    archived_time = datetime(2026, 12, 18, 11, 30, tzinfo=timezone.utc)
    clock = FakeClock(created_time)
    prompt_repo = MockPromptRepository()
    svc = PromptService(
        MockUnitOfWork(
            prompts=prompt_repo,
            experiments=MockExperimentRepository(prompt_repo),
        ),
        clock=clock,
    )
    created = await svc.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="clocked-prompt",
        template="Hello",
        created_by=SEED_OWNER_ID,
    )

    assert created.created_at == created_time
    assert created.updated_at == created_time
    assert created.versions[0].created_at == created_time

    clock.current = archived_time
    archived = await svc.archive_prompt(PROJECT_A_ID, "clocked-prompt")

    assert archived.archived_at == archived_time


@pytest.mark.asyncio
async def test_create_prompt_with_v1_uses_single_clock_snapshot():
    class AdvancingClock:
        def __init__(self, start: datetime) -> None:
            self.current = start
            self.calls = 0

        def now(self) -> datetime:
            value = self.current + timedelta(microseconds=self.calls)
            self.calls += 1
            return value

    start = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    clock = AdvancingClock(start)
    svc = PromptService(MockUnitOfWork(prompts=MockPromptRepository()), clock=clock)

    created = await svc.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="single-clock-call",
        template="Hello",
        created_by=SEED_OWNER_ID,
    )

    assert clock.calls == 1
    assert created.created_at == start
    assert created.updated_at == start
    assert created.versions[0].created_at == start


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "repo_error",
    [
        DuplicateEntityError("race-prompt"),
        DuplicatePromptError("race-prompt"),
    ],
)
async def test_create_prompt_maps_duplicate_repository_error_to_conflict(
    monkeypatch: pytest.MonkeyPatch,
    repo_error: Exception,
):
    repo = MockPromptRepository()
    monkeypatch.setattr(repo, "get_prompt", AsyncMock(return_value=None))
    monkeypatch.setattr(repo, "create_prompt", AsyncMock(side_effect=repo_error))
    svc = PromptService(MockUnitOfWork(prompts=repo))

    with pytest.raises(ConflictError, match="already exists"):
        await svc.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="race-prompt",
            template="Hello",
            created_by=SEED_OWNER_ID,
        )


@pytest.mark.asyncio
async def test_create_prompt_does_not_mask_generic_value_error_as_conflict(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    monkeypatch.setattr(repo, "get_prompt", AsyncMock(return_value=None))
    monkeypatch.setattr(
        repo,
        "create_prompt",
        AsyncMock(side_effect=ValueError("unexpected repo bug")),
    )
    svc = PromptService(MockUnitOfWork(prompts=repo))

    with pytest.raises(ValueError, match="unexpected repo bug"):
        await svc.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="bug-prompt",
            template="Hello",
            created_by=SEED_OWNER_ID,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("reserved_label", ["latest", "0", "1", "01", "42"])
async def test_create_prompt_rejects_reserved_or_numeric_labels(
    service: PromptService, reserved_label: str
):
    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="reserved-label-test",
            template="Hello",
            created_by=SEED_OWNER_ID,
            labels=[reserved_label],
        )

    listed = await service.list_prompts(PROJECT_A_ID)
    assert listed.pagination.total_items == 0


@pytest.mark.asyncio
async def test_create_prompt_allows_non_reserved_alphanumeric_labels(
    service: PromptService,
):
    response = await service.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="alnum-labels",
        template="Hello",
        created_by=SEED_OWNER_ID,
        labels=["v1", "2026-release", "latest-beta"],
    )

    assert response.labels == {"2026-release": 1, "latest-beta": 1, "v1": 1}


@pytest.mark.asyncio
async def test_create_prompt_rejects_too_many_labels(service: PromptService):
    too_many = [f"label-{i}" for i in range(MAX_PROMPT_LABELS + 1)]
    with pytest.raises(BadRequestError, match=str(MAX_PROMPT_LABELS)):
        await service.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="too-many-labels",
            template="Hello",
            created_by=SEED_OWNER_ID,
            labels=too_many,
        )


@pytest.mark.asyncio
async def test_archive_prompt_uses_has_running_experiment_predicate(
    monkeypatch: pytest.MonkeyPatch,
):
    prompts = MockPromptRepository()
    experiments = MockExperimentRepository(prompts)
    svc = PromptService(MockUnitOfWork(prompts=prompts, experiments=experiments))

    has_running_spy = AsyncMock(wraps=experiments.has_running_experiment)
    list_experiments_spy = AsyncMock(wraps=experiments.list_experiments)
    monkeypatch.setattr(experiments, "has_running_experiment", has_running_spy)
    monkeypatch.setattr(experiments, "list_experiments", list_experiments_spy)

    # Seeded code-reviewer has a running experiment
    with pytest.raises(ConflictError, match="running experiment"):
        await svc.archive_prompt(SEED_PROJECT_ID, "code-reviewer")

    has_running_spy.assert_awaited_once()
    list_experiments_spy.assert_not_awaited()
