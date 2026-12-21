import pytest

from app.repositories.mock.prompt_mock_repository import (
    DuplicatePromptError,
    MockPromptRepository,
)
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.prompt_service import PromptService

from typing import Any, cast
from unittest.mock import MagicMock
from datetime import datetime, timezone
from uuid import UUID
from app.interfaces.repositories.errors import DuplicateEntityError
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID

PROJECT_A_ID = UUID("77777777-7777-7777-7777-777777777701")


@pytest.fixture()
def service() -> PromptService:
    return PromptService(MockPromptRepository())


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
async def test_archive_prompt_checks_active_labels_in_single_repo_call():
    repo = MagicMock(wraps=MockPromptRepository())
    svc = PromptService(repo)

    await svc.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="labeled-prompt",
        template="Hello",
        created_by=SEED_OWNER_ID,
        labels=["production"],
    )
    repo.reset_mock()

    with pytest.raises(ConflictError, match="production"):
        await svc.archive_prompt(PROJECT_A_ID, "labeled-prompt")

    repo.has_active_labels.assert_not_called()
    repo.get_labels_for_prompt.assert_called_once_with(PROJECT_A_ID, "labeled-prompt")
    repo.archive_prompt.assert_not_called()


@pytest.mark.asyncio
async def test_create_prompt_does_not_requery_labels_after_upsert():
    repo = MagicMock(wraps=MockPromptRepository())
    svc = PromptService(repo)

    response = await svc.create_prompt_with_v1(
        project_id=PROJECT_A_ID,
        name="no-requery",
        template="Hello",
        created_by=SEED_OWNER_ID,
        labels=["staging", "production"],
    )

    assert response.labels == {"production": 1, "staging": 1}
    repo.get_labels_for_prompt.assert_not_called()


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
    svc = PromptService(MockPromptRepository(), clock=clock)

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
    from datetime import timedelta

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
    svc = PromptService(MockPromptRepository(), clock=clock)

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
    repo_error: Exception,
):
    repo = MagicMock(wraps=MockPromptRepository())
    repo.get_prompt.return_value = None
    repo.create_prompt.side_effect = repo_error
    svc = PromptService(repo)

    with pytest.raises(ConflictError, match="already exists"):
        await svc.create_prompt_with_v1(
            project_id=PROJECT_A_ID,
            name="race-prompt",
            template="Hello",
            created_by=SEED_OWNER_ID,
        )


@pytest.mark.asyncio
async def test_create_prompt_does_not_mask_generic_value_error_as_conflict():
    repo = MagicMock(wraps=MockPromptRepository())
    repo.get_prompt.return_value = None
    repo.create_prompt.side_effect = ValueError("unexpected repo bug")
    svc = PromptService(repo)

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
