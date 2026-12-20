import pytest

from repositories.mock.prompt_mock_repository import MockPromptRepository
from repositories.mock.project_mock_repository import SEED_PROJECT_ID
from schemas.labels import AssignPromptLabelRequest
from services.errors import BadRequestError, ConflictError, NotFoundError
from services.prompt_label_service import PromptLabelService


@pytest.fixture()
def service() -> PromptLabelService:
    return PromptLabelService(MockPromptRepository())


@pytest.mark.asyncio
async def test_assign_label_creates_then_updates_label(service: PromptLabelService):
    assigned = await service.assign_label(
        SEED_PROJECT_ID,
        "code-reviewer",
        "production",
        AssignPromptLabelRequest(version_number=1),
    )
    assert assigned.status == "assigned"
    assert assigned.version_number == 1

    updated = await service.assign_label(
        SEED_PROJECT_ID,
        "code-reviewer",
        "production",
        AssignPromptLabelRequest(version_number=2),
    )
    assert updated.status == "updated"
    assert updated.version_number == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_id", "prompt_name", "label_value", "assignment_request"),
    [
        ("", "code-reviewer", "production", AssignPromptLabelRequest(version_number=1)),
        (
            SEED_PROJECT_ID,
            "Invalid_Name",
            "production",
            AssignPromptLabelRequest(version_number=1),
        ),
        (
            SEED_PROJECT_ID,
            "code-reviewer",
            "latest",
            AssignPromptLabelRequest(version_number=1),
        ),
        (
            SEED_PROJECT_ID,
            "code-reviewer",
            "1",
            AssignPromptLabelRequest(version_number=1),
        ),
        (
            SEED_PROJECT_ID,
            "code-reviewer",
            "production",
            AssignPromptLabelRequest.model_construct(version_number=0),
        ),
    ],
)
async def test_assign_label_validates_direct_service_inputs(
    service: PromptLabelService,
    project_id: str,
    prompt_name: str,
    label_value: str,
    assignment_request: AssignPromptLabelRequest,
):
    with pytest.raises(BadRequestError):
        await service.assign_label(
            project_id, prompt_name, label_value, assignment_request
        )


@pytest.mark.asyncio
async def test_assign_label_rejects_missing_prompt_version_and_archived_prompt(
    service: PromptLabelService,
):
    with pytest.raises(NotFoundError):
        await service.assign_label(
            SEED_PROJECT_ID,
            "missing",
            "production",
            AssignPromptLabelRequest(version_number=1),
        )

    with pytest.raises(NotFoundError):
        await service.assign_label(
            SEED_PROJECT_ID,
            "code-reviewer",
            "production",
            AssignPromptLabelRequest(version_number=99),
        )

    with pytest.raises(ConflictError):
        await service.assign_label(
            SEED_PROJECT_ID,
            "old-archived-prompt",
            "production",
            AssignPromptLabelRequest(version_number=1),
        )


@pytest.mark.asyncio
async def test_delete_label_validates_missing_and_archived_resources(
    service: PromptLabelService,
):
    with pytest.raises(NotFoundError):
        await service.delete_label(SEED_PROJECT_ID, "code-reviewer", "production")

    with pytest.raises(NotFoundError):
        await service.delete_label(SEED_PROJECT_ID, "missing", "production")

    with pytest.raises(ConflictError):
        await service.delete_label(SEED_PROJECT_ID, "old-archived-prompt", "production")
