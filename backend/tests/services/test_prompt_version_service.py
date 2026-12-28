from datetime import datetime, timezone
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.interfaces.repositories.errors import DuplicateEntityError
from app.models.prompt import PromptVersionRecord
from app.repositories.mock.auth_mock_repository import SEED_OWNER_ID
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.prompt_version import CreatePromptVersionRequest
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.prompt_version_service import PromptVersionService


@pytest.fixture()
def service() -> PromptVersionService:
    return PromptVersionService(MockUnitOfWork(prompts=MockPromptRepository()))


@pytest.mark.asyncio
async def test_create_version_returns_immutable_version_response(
    service: PromptVersionService,
):
    request = CreatePromptVersionRequest(
        template="Improved welcome: {{user_name}}",
        config={"temperature": 0.2},
        change_summary="Improve greeting",
    )

    response = await service.create_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="welcome-email",
        request=request,
        created_by=SEED_OWNER_ID,
    )

    assert response.version_number == 2
    assert response.template == request.template
    assert response.config == request.config
    assert response.change_summary == request.change_summary
    assert response.created_by == SEED_OWNER_ID
    assert response.created_by_type == "user"


@pytest.mark.asyncio
async def test_create_version_rejects_archived_prompt(
    service: PromptVersionService,
):
    with pytest.raises(ConflictError):
        await service.create_version(
            project_id=SEED_PROJECT_ID,
            prompt_name="old-archived-prompt",
            request=CreatePromptVersionRequest(template="Should fail"),
            created_by=SEED_OWNER_ID,
        )


@pytest.mark.asyncio
async def test_direct_inputs_are_validated(service: PromptVersionService):
    with pytest.raises(BadRequestError):
        await service.get_version(SEED_PROJECT_ID, "welcome-email", 0)

    with pytest.raises(BadRequestError):
        await service.list_versions(SEED_PROJECT_ID, "welcome-email", page=0)

    with pytest.raises(BadRequestError):
        await service.get_version_by_label(
            SEED_PROJECT_ID,
            "welcome-email",
            "Invalid_Label",
        )


@pytest.mark.asyncio
async def test_missing_label_and_version_are_not_found(
    service: PromptVersionService,
):
    with pytest.raises(NotFoundError):
        await service.get_version(SEED_PROJECT_ID, "welcome-email", 99)

    with pytest.raises(NotFoundError):
        await service.get_version_by_label(
            SEED_PROJECT_ID,
            "welcome-email",
            "staging",
        )


@pytest.mark.asyncio
async def test_list_versions_preserves_newest_first_pagination(
    service: PromptVersionService,
):
    await service.create_version(
        SEED_PROJECT_ID,
        "code-reviewer",
        CreatePromptVersionRequest(template="v3"),
        created_by=SEED_OWNER_ID,
    )

    response = await service.list_versions(
        SEED_PROJECT_ID,
        "code-reviewer",
        page=1,
        page_size=2,
    )

    assert [item.version_number for item in response.items] == [3, 2]
    assert response.pagination.total_items == 3
    assert response.pagination.total_pages == 2


@pytest.mark.asyncio
async def test_slug_over_max_length_is_rejected(service: PromptVersionService):
    too_long = "a" * 101

    with pytest.raises(BadRequestError):
        await service.create_version(
            SEED_PROJECT_ID,
            too_long,
            CreatePromptVersionRequest(template="Hello"),
            created_by=SEED_OWNER_ID,
        )

    with pytest.raises(BadRequestError):
        await service.get_version(SEED_PROJECT_ID, too_long, 1)

    with pytest.raises(BadRequestError):
        await service.list_versions(SEED_PROJECT_ID, too_long)

    with pytest.raises(BadRequestError):
        await service.get_version_by_label(SEED_PROJECT_ID, too_long, "production")

    with pytest.raises(BadRequestError):
        await service.get_version_by_label(SEED_PROJECT_ID, "welcome-email", too_long)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", ["", "   ", "not-a-uuid"])
async def test_blank_project_id_and_created_by_are_rejected(
    service: PromptVersionService, bad_id: str
):
    invalid_uuid = cast(Any, bad_id)
    with pytest.raises(BadRequestError):
        await service.create_version(
            invalid_uuid,
            "welcome-email",
            CreatePromptVersionRequest(template="Hello"),
            created_by=SEED_OWNER_ID,
        )

    with pytest.raises(BadRequestError):
        await service.create_version(
            SEED_PROJECT_ID,
            "welcome-email",
            CreatePromptVersionRequest(template="Hello"),
            created_by=invalid_uuid,
        )

    with pytest.raises(BadRequestError):
        await service.get_version(invalid_uuid, "welcome-email", 1)

    with pytest.raises(BadRequestError):
        await service.list_versions(invalid_uuid, "welcome-email")

    with pytest.raises(BadRequestError):
        await service.get_version_by_label(invalid_uuid, "welcome-email", "production")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_value", [True, False, "1"])
async def test_version_number_and_pagination_reject_bool_and_non_int(
    service: PromptVersionService, bad_value: Any
):
    with pytest.raises(BadRequestError):
        await service.get_version(SEED_PROJECT_ID, "welcome-email", bad_value)

    with pytest.raises(BadRequestError):
        await service.list_versions(SEED_PROJECT_ID, "welcome-email", page=bad_value)

    with pytest.raises(BadRequestError):
        await service.list_versions(
            SEED_PROJECT_ID, "welcome-email", page_size=bad_value
        )


@pytest.mark.asyncio
async def test_create_version_rejects_blank_template_and_preserves_whitespace(
    service: PromptVersionService,
):
    blank_request = CreatePromptVersionRequest.model_construct(
        template="   \n\t  ",
        config={},
        change_summary=None,
    )
    with pytest.raises(BadRequestError):
        await service.create_version(
            SEED_PROJECT_ID,
            "welcome-email",
            blank_request,
            created_by=SEED_OWNER_ID,
        )

    created = await service.create_version(
        SEED_PROJECT_ID,
        "welcome-email",
        CreatePromptVersionRequest(template="  Hello {{user_name}}  "),
        created_by=SEED_OWNER_ID,
    )
    assert created.template == "  Hello {{user_name}}  "


@pytest.mark.asyncio
async def test_get_version_by_label_checks_prompt_only_once(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    get_prompt_spy = AsyncMock(wraps=repo.get_prompt)
    get_label_version_spy = AsyncMock(wraps=repo.get_label_version)
    get_prompt_version_spy = AsyncMock(wraps=repo.get_prompt_version)
    monkeypatch.setattr(repo, "get_prompt", get_prompt_spy)
    monkeypatch.setattr(repo, "get_label_version", get_label_version_spy)
    monkeypatch.setattr(repo, "get_prompt_version", get_prompt_version_spy)
    svc = PromptVersionService(MockUnitOfWork(prompts=repo))

    response = await svc.get_version_by_label(
        SEED_PROJECT_ID,
        "welcome-email",
        "production",
    )

    assert response.version_number == 1
    assert response.prompt_name == "welcome-email"
    get_prompt_spy.assert_awaited_once_with(
        SEED_PROJECT_ID, "welcome-email", for_update=False
    )
    get_label_version_spy.assert_awaited_once_with(
        project_id=SEED_PROJECT_ID,
        prompt_name="welcome-email",
        label_value="production",
    )
    get_prompt_version_spy.assert_awaited_once_with(
        project_id=SEED_PROJECT_ID,
        prompt_name="welcome-email",
        version_number=1,
    )


class FakeClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


@pytest.mark.asyncio
async def test_create_version_uses_injected_clock():
    created_time = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    repo = MockPromptRepository()
    svc = PromptVersionService(
        MockUnitOfWork(prompts=repo), clock=FakeClock(created_time)
    )

    response = await svc.create_version(
        project_id=SEED_PROJECT_ID,
        prompt_name="welcome-email",
        request=CreatePromptVersionRequest(template="Clocked v2"),
        created_by=SEED_OWNER_ID,
    )

    assert response.created_at == created_time
    prompt = await repo.get_prompt(SEED_PROJECT_ID, "welcome-email")
    assert prompt is not None
    assert prompt.updated_at == created_time


@pytest.mark.asyncio
async def test_create_version_maps_duplicate_repository_error_to_conflict(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    monkeypatch.setattr(
        repo,
        "create_prompt_version",
        AsyncMock(side_effect=DuplicateEntityError("duplicate version number")),
    )
    svc = PromptVersionService(MockUnitOfWork(prompts=repo))

    with pytest.raises(ConflictError, match="Version conflict"):
        await svc.create_version(
            project_id=SEED_PROJECT_ID,
            prompt_name="welcome-email",
            request=CreatePromptVersionRequest(template="Concurrent v2"),
            created_by=SEED_OWNER_ID,
        )


@pytest.mark.asyncio
async def test_create_version_does_not_mask_generic_value_error_as_conflict(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    monkeypatch.setattr(
        repo,
        "create_prompt_version",
        AsyncMock(side_effect=ValueError("unexpected repo bug")),
    )
    svc = PromptVersionService(MockUnitOfWork(prompts=repo))

    with pytest.raises(ValueError, match="unexpected repo bug"):
        await svc.create_version(
            project_id=SEED_PROJECT_ID,
            prompt_name="welcome-email",
            request=CreatePromptVersionRequest(template="Buggy v2"),
            created_by=SEED_OWNER_ID,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("reserved_label", ["latest", "0", "1", "01", "42"])
async def test_get_version_by_label_rejects_reserved_or_numeric_labels(
    monkeypatch: pytest.MonkeyPatch,
    reserved_label: str,
):
    repo = MockPromptRepository()
    get_prompt_spy = AsyncMock(wraps=repo.get_prompt)
    get_label_version_spy = AsyncMock(wraps=repo.get_label_version)
    monkeypatch.setattr(repo, "get_prompt", get_prompt_spy)
    monkeypatch.setattr(repo, "get_label_version", get_label_version_spy)
    svc = PromptVersionService(MockUnitOfWork(prompts=repo))

    with pytest.raises(BadRequestError):
        await svc.get_version_by_label(
            SEED_PROJECT_ID,
            "welcome-email",
            reserved_label,
        )

    get_prompt_spy.assert_not_awaited()
    get_label_version_spy.assert_not_awaited()


def test_prompt_version_record_enforces_paired_attribution_invariant():
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="created_by and created_by_type"):
        PromptVersionRecord(
            id=uuid4(),
            prompt_id=uuid4(),
            project_id=SEED_PROJECT_ID,
            prompt_name="welcome-email",
            version_number=1,
            template="Hi",
            config={},
            change_summary=None,
            created_by=SEED_OWNER_ID,
            created_by_type=None,
            created_at=now,
        )

    with pytest.raises(ValueError, match="created_by and created_by_type"):
        PromptVersionRecord(
            id=uuid4(),
            prompt_id=uuid4(),
            project_id=SEED_PROJECT_ID,
            prompt_name="welcome-email",
            version_number=1,
            template="Hi",
            config={},
            change_summary=None,
            created_by=None,
            created_by_type="user",
            created_at=now,
        )

    anonymous = PromptVersionRecord(
        id=uuid4(),
        prompt_id=uuid4(),
        project_id=SEED_PROJECT_ID,
        prompt_name="welcome-email",
        version_number=1,
        template="Hi",
        config={},
        change_summary=None,
        created_by=None,
        created_by_type=None,
        created_at=now,
    )
    assert anonymous.created_by is None
    assert anonymous.created_by_type is None
