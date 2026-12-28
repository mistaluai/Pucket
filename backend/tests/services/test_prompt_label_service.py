from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from app.repositories.mock.experiment_mock_repository import MockExperimentRepository
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import MockPromptRepository
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.labels import AssignPromptLabelRequest
from app.services.errors import BadRequestError, ConflictError, NotFoundError
from app.services.prompt_label_service import PromptLabelService


@pytest.fixture()
def service() -> PromptLabelService:
    prompts = MockPromptRepository()
    return PromptLabelService(
        MockUnitOfWork(prompts=prompts, experiments=MockExperimentRepository(prompts))
    )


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
async def test_assign_label_uses_atomic_upsert_without_fetching_all_labels(
    monkeypatch: pytest.MonkeyPatch,
):
    repo = MockPromptRepository()
    get_labels_spy = AsyncMock(wraps=repo.get_labels_for_prompt)
    monkeypatch.setattr(repo, "get_labels_for_prompt", get_labels_spy)
    svc = PromptLabelService(
        MockUnitOfWork(prompts=repo, experiments=MockExperimentRepository(repo))
    )

    assigned = await svc.assign_label(
        SEED_PROJECT_ID,
        "code-reviewer",
        "production",
        AssignPromptLabelRequest(version_number=1),
    )
    updated = await svc.assign_label(
        SEED_PROJECT_ID,
        "code-reviewer",
        "production",
        AssignPromptLabelRequest(version_number=2),
    )

    assert assigned.status == "assigned"
    assert updated.status == "updated"
    get_labels_spy.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_id", "prompt_name", "label_value", "assignment_request"),
    [
        (
            cast(Any, ""),
            "code-reviewer",
            "production",
            AssignPromptLabelRequest(version_number=1),
        ),
        (
            cast(Any, "not-a-uuid"),
            "code-reviewer",
            "production",
            AssignPromptLabelRequest(version_number=1),
        ),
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
    project_id: UUID,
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


@pytest.mark.asyncio
async def test_delete_label_removes_existing_label_and_is_not_repeatable(
    service: PromptLabelService,
):
    deleted = await service.delete_label(SEED_PROJECT_ID, "welcome-email", "production")
    assert deleted.status == "deleted"
    assert deleted.project_id == SEED_PROJECT_ID
    assert deleted.prompt_name == "welcome-email"
    assert deleted.label_value == "production"

    with pytest.raises(NotFoundError):
        await service.delete_label(SEED_PROJECT_ID, "welcome-email", "production")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_id", "prompt_name", "label_value"),
    [
        (cast(Any, ""), "welcome-email", "production"),
        (cast(Any, "not-a-uuid"), "welcome-email", "production"),
        (SEED_PROJECT_ID, "Invalid_Name", "production"),
        (SEED_PROJECT_ID, "welcome-email", "latest"),
        (SEED_PROJECT_ID, "welcome-email", "01"),
    ],
)
async def test_delete_label_validates_direct_service_inputs(
    service: PromptLabelService,
    project_id: UUID,
    prompt_name: str,
    label_value: str,
):
    with pytest.raises(BadRequestError):
        await service.delete_label(project_id, prompt_name, label_value)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_version", [True, False, "1"])
async def test_assign_label_rejects_bool_and_non_int_version_number(
    service: PromptLabelService,
    bad_version: Any,
):
    with pytest.raises(BadRequestError):
        await service.assign_label(
            SEED_PROJECT_ID,
            "code-reviewer",
            "production",
            AssignPromptLabelRequest.model_construct(version_number=bad_version),
        )


@pytest.mark.asyncio
async def test_delete_label_blocked_for_active_experiment_fallback_until_completed():
    prompts = MockPromptRepository()
    experiments = MockExperimentRepository(prompts)
    uow = MockUnitOfWork(prompts=prompts, experiments=experiments)
    svc = PromptLabelService(uow)

    await prompts.upsert_label(SEED_PROJECT_ID, "code-reviewer", "fallback-lbl", 1)
    prompt = await prompts.get_prompt(SEED_PROJECT_ID, "code-reviewer")
    assert prompt is not None
    exp = await experiments.create_experiment(
        project_id=SEED_PROJECT_ID,
        prompt_id=prompt.id,
        prompt_name="code-reviewer",
        name="fallback-exp",
        fallback_type="label",
        fallback_label="fallback-lbl",
    )

    # Blocked while draft / running / paused
    for status_value in ("draft", "running", "paused"):
        if status_value != "draft":
            await experiments.set_status(SEED_PROJECT_ID, exp.id, status_value)
        with pytest.raises(ConflictError, match="fallback"):
            await svc.delete_label(SEED_PROJECT_ID, "code-reviewer", "fallback-lbl")

    # Allowed once completed
    await experiments.set_status(SEED_PROJECT_ID, exp.id, "completed")
    deleted = await svc.delete_label(SEED_PROJECT_ID, "code-reviewer", "fallback-lbl")
    assert deleted.status == "deleted"
