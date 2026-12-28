from typing import Any, cast
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models.constants import MAX_EXPERIMENT_VARIANTS
from app.repositories.mock.experiment_mock_repository import MockExperimentRepository
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    SEED_REVIEWER_V1_ID,
    SEED_REVIEWER_V2_ID,
    SEED_WELCOME_V1_ID,
)
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.experiments import (
    CreateExperimentRequest,
    ExperimentStatusRequest,
    ExperimentVariantRequest,
)
from app.services.errors import BadRequestError, ConflictError
from app.services.experiment_service import ExperimentService


def _request(
    *,
    name: str = "new-experiment",
    fallback_type: str = "version",
    fallback_version_id=SEED_REVIEWER_V1_ID,
    fallback_label=None,
) -> CreateExperimentRequest:
    return CreateExperimentRequest(
        name=name,
        prompt_name="code-reviewer",
        variants=[
            ExperimentVariantRequest(
                prompt_version_id=SEED_REVIEWER_V1_ID,
                key="control",
                traffic_weight=50,
            ),
            ExperimentVariantRequest(
                prompt_version_id=SEED_REVIEWER_V2_ID,
                key="treatment",
                traffic_weight=50,
            ),
        ],
        fallback_type=cast(Any, fallback_type),
        fallback_version_id=fallback_version_id,
        fallback_label=fallback_label,
    )


@pytest.fixture()
def repositories():
    prompts = MockPromptRepository()
    experiments = MockExperimentRepository(prompts)
    return prompts, experiments


@pytest.fixture()
def service(repositories):
    prompts, experiments = repositories
    return ExperimentService(MockUnitOfWork(prompts=prompts, experiments=experiments))


@pytest.mark.asyncio
async def test_create_get_and_list_experiment(service: ExperimentService):
    created = await service.create_experiment(SEED_PROJECT_ID, _request())

    assert created.status == "draft"
    assert created.prompt_name == "code-reviewer"
    assert [variant.version_number for variant in created.variants] == [1, 2]
    assert sum(variant.traffic_weight for variant in created.variants) == 100
    fetched = await service.get_experiment(SEED_PROJECT_ID, created.id)
    assert fetched.id == created.id
    listed = await service.list_experiments(SEED_PROJECT_ID)
    assert any(item.id == created.id for item in listed.items)


@pytest.mark.asyncio
async def test_create_experiment_duplicate_name_raises_conflict(
    service: ExperimentService,
):
    await service.create_experiment(SEED_PROJECT_ID, _request(name="dup-exp"))
    with pytest.raises(ConflictError):
        await service.create_experiment(SEED_PROJECT_ID, _request(name="dup-exp"))


@pytest.mark.asyncio
async def test_cannot_start_experiment_after_prompt_is_archived(
    repositories, service: ExperimentService
):
    prompts, _ = repositories
    created = await service.create_experiment(
        SEED_PROJECT_ID, _request(name="archived-after-create")
    )
    await prompts.archive_prompt(SEED_PROJECT_ID, "code-reviewer")

    with pytest.raises(ConflictError, match="archived prompt"):
        await service.update_status(
            SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="running")
        )


@pytest.mark.asyncio
async def test_create_experiment_supports_dynamic_label_fallback(
    repositories, service: ExperimentService
):
    prompts, _ = repositories
    await prompts.upsert_label(
        SEED_PROJECT_ID, "code-reviewer", "experiment-fallback", 1
    )

    created = await service.create_experiment(
        SEED_PROJECT_ID,
        _request(
            name="label-fallback-experiment",
            fallback_type="label",
            fallback_version_id=None,
            fallback_label="experiment-fallback",
        ),
    )
    assert created.fallback_type == "label"
    assert created.fallback_label == "experiment-fallback"

    await service.update_status(
        SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="running")
    )
    await service.update_status(
        SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="paused")
    )
    resolved = await service.resolve(SEED_PROJECT_ID, created.id, "subject-1")
    assert resolved.is_fallback is True
    assert resolved.experiment_id is None
    assert resolved.version_number == 1

    await prompts.upsert_label(
        SEED_PROJECT_ID, "code-reviewer", "experiment-fallback", 2
    )
    resolved_after_label_change = await service.resolve(
        SEED_PROJECT_ID, created.id, "subject-1"
    )
    assert resolved_after_label_change.version_number == 2


@pytest.mark.asyncio
async def test_resolution_is_deterministic_and_lifecycle_is_enforced(
    service: ExperimentService,
):
    created = await service.create_experiment(SEED_PROJECT_ID, _request())
    with pytest.raises(ConflictError):
        await service.resolve(SEED_PROJECT_ID, created.id, "subject-1")

    await service.update_status(
        SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="running")
    )
    first = await service.resolve(SEED_PROJECT_ID, created.id, "subject-1")
    second = await service.resolve(SEED_PROJECT_ID, created.id, "subject-1")
    assert first.prompt_version_id == second.prompt_version_id
    assert first.variant_key == second.variant_key
    assert first.experiment_id == created.id
    assert first.is_fallback is False

    await service.update_status(
        SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="paused")
    )
    fallback = await service.resolve(SEED_PROJECT_ID, created.id, "subject-1")
    assert fallback.experiment_id is None
    assert fallback.fallback_source == "version"

    await service.update_status(
        SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="completed")
    )
    with pytest.raises(ConflictError, match="cannot be resolved"):
        await service.resolve(SEED_PROJECT_ID, created.id, "subject-1")
    with pytest.raises(ConflictError):
        await service.update_status(
            SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="running")
        )


@pytest.mark.asyncio
async def test_create_rejects_cross_prompt_versions_and_invalid_fallback(
    service: ExperimentService,
):
    request = _request()
    request.variants[0].prompt_version_id = SEED_WELCOME_V1_ID
    with pytest.raises(BadRequestError, match="selected prompt"):
        await service.create_experiment(SEED_PROJECT_ID, request)

    with pytest.raises(BadRequestError, match="Fallback version"):
        await service.create_experiment(
            SEED_PROJECT_ID,
            _request(name="wrong-fallback", fallback_version_id=SEED_WELCOME_V1_ID),
        )


def test_schema_rejects_non_100_weights_zero_weight_too_many_variants_and_bad_fallback():
    with pytest.raises(ValidationError, match="exactly 100"):
        CreateExperimentRequest(
            name="bad-weights",
            prompt_name="code-reviewer",
            variants=[
                ExperimentVariantRequest(
                    prompt_version_id=SEED_REVIEWER_V1_ID,
                    key="a",
                    traffic_weight=40,
                ),
                ExperimentVariantRequest(
                    prompt_version_id=SEED_REVIEWER_V2_ID,
                    key="b",
                    traffic_weight=40,
                ),
            ],
            fallback_type="version",
            fallback_version_id=SEED_REVIEWER_V1_ID,
        )
    bad_variant: dict[str, Any] = {
        "prompt_version_id": SEED_REVIEWER_V1_ID,
        "key": "zero",
        "traffic_weight": 0,
    }
    with pytest.raises(ValidationError):
        ExperimentVariantRequest.model_validate(bad_variant)
    with pytest.raises(ValidationError):
        CreateExperimentRequest(
            name="too-many",
            prompt_name="code-reviewer",
            variants=[
                ExperimentVariantRequest(
                    prompt_version_id=uuid4(),
                    key=f"v{i}",
                    traffic_weight=1,
                )
                for i in range(MAX_EXPERIMENT_VARIANTS + 1)
            ],
            fallback_type="version",
            fallback_version_id=SEED_REVIEWER_V1_ID,
        )
    with pytest.raises(ValidationError, match="requires fallback_label"):
        CreateExperimentRequest(
            name="bad-fallback",
            prompt_name="code-reviewer",
            variants=[
                ExperimentVariantRequest(
                    prompt_version_id=SEED_REVIEWER_V1_ID,
                    key="a",
                    traffic_weight=50,
                ),
                ExperimentVariantRequest(
                    prompt_version_id=SEED_REVIEWER_V2_ID,
                    key="b",
                    traffic_weight=50,
                ),
            ],
            fallback_type="label",
            fallback_version_id=SEED_REVIEWER_V1_ID,
        )


@pytest.mark.asyncio
async def test_experiment_operations_emit_consistent_info_logs(
    service: ExperimentService, caplog
):
    with caplog.at_level("INFO", logger="app.services.experiment_service"):
        created = await service.create_experiment(SEED_PROJECT_ID, _request())
        await service.update_status(
            SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="running")
        )
        await service.resolve(SEED_PROJECT_ID, created.id, "subject-1")

    messages = [record.getMessage() for record in caplog.records]
    assert any(message.startswith("Prompt experiment created:") for message in messages)
    assert any(
        message.startswith("Prompt experiment status updated:") for message in messages
    )
    assert any(
        message.startswith("Prompt experiment resolved:") for message in messages
    )


@pytest.mark.asyncio
async def test_update_status_raises_conflict_on_concurrent_status_change(
    repositories,
    service: ExperimentService,
    monkeypatch: pytest.MonkeyPatch,
):
    _, experiments = repositories
    created = await service.create_experiment(SEED_PROJECT_ID, _request(name="cas-exp"))
    original_set_status = experiments.set_status

    async def concurrent_transition(*args: Any, **kwargs: Any):
        # Simulate another transaction moving the row to 'running' first.
        await original_set_status(SEED_PROJECT_ID, created.id, "running")
        return await original_set_status(*args, **kwargs)

    monkeypatch.setattr(experiments, "set_status", concurrent_transition)

    with pytest.raises(ConflictError, match="changed concurrently"):
        await service.update_status(
            SEED_PROJECT_ID, created.id, ExperimentStatusRequest(status="running")
        )
