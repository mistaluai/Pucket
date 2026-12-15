import pytest

from repositories.mock.prompt_mock_repository import MockPromptRepository
from services.errors import BadRequestError, ConflictError, NotFoundError
from services.prompt_service import PromptService


@pytest.fixture()
def service() -> PromptService:
    return PromptService(MockPromptRepository())


@pytest.mark.asyncio
async def test_create_validates_and_deduplicates_labels(service: PromptService):
    response = await service.create_prompt_with_v1(
        project_id="project-a",
        name="summary-prompt",
        template="Summarize {{text}}",
        created_by="user-1",
        labels=["staging", "production", "staging"],
    )

    assert response.labels == {"production": 1, "staging": 1}
    assert response.versions[0].version == 1


@pytest.mark.asyncio
async def test_invalid_create_does_not_mutate_repository(service: PromptService):
    with pytest.raises(BadRequestError):
        await service.create_prompt_with_v1(
            project_id="project-a",
            name="invalid_name",
            template="Hello",
            created_by="user-1",
        )

    listed = await service.list_prompts("project-a")
    assert listed.pagination.total_items == 0


@pytest.mark.asyncio
async def test_direct_service_pagination_is_validated(service: PromptService):
    with pytest.raises(BadRequestError):
        await service.list_prompts("project-a", page=0)

    with pytest.raises(BadRequestError):
        await service.list_prompts("project-a", page_size=101)


@pytest.mark.asyncio
async def test_archive_missing_prompt_is_not_found(service: PromptService):
    with pytest.raises(NotFoundError):
        await service.archive_prompt("project-a", "missing-prompt")


@pytest.mark.asyncio
async def test_duplicate_prompt_is_a_conflict(service: PromptService):
    await service.create_prompt_with_v1(
        project_id="project-a",
        name="duplicate-prompt",
        template="Hello",
        created_by="user-1",
    )

    with pytest.raises(ConflictError):
        await service.create_prompt_with_v1(
            project_id="project-a",
            name="duplicate-prompt",
            template="Hello again",
            created_by="user-1",
        )
