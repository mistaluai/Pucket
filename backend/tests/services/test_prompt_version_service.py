import pytest

from repositories.mock.prompt_mock_repository import MockPromptRepository
from repositories.mock.project_mock_repository import SEED_PROJECT_ID
from schemas.prompt_version import CreatePromptVersionRequest
from services.errors import BadRequestError, ConflictError, NotFoundError
from services.prompt_version_service import PromptVersionService


@pytest.fixture()
def service() -> PromptVersionService:
    return PromptVersionService(MockPromptRepository())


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
        created_by="user-1",
    )

    assert response.version_number == 2
    assert response.template == request.template
    assert response.config == request.config
    assert response.change_summary == request.change_summary
    assert response.created_by == "user-1"


@pytest.mark.asyncio
async def test_create_version_rejects_archived_prompt(
    service: PromptVersionService,
):
    with pytest.raises(ConflictError):
        await service.create_version(
            project_id=SEED_PROJECT_ID,
            prompt_name="old-archived-prompt",
            request=CreatePromptVersionRequest(template="Should fail"),
            created_by="user-1",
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
        created_by="user-1",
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
