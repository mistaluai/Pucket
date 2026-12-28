import pytest

from app.repositories.mock.experiment_mock_repository import (
    MockExperimentRepository,
    SEED_EXPERIMENT_ID,
)
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    SEED_REVIEWER_V1_ID,
)


@pytest.mark.asyncio
async def test_seeded_experiment_has_two_same_prompt_variants_and_full_allocation():
    prompts = MockPromptRepository()
    repository = MockExperimentRepository(prompts)

    experiment = await repository.get_experiment(SEED_PROJECT_ID, SEED_EXPERIMENT_ID)
    variants = await repository.get_variants(SEED_PROJECT_ID, SEED_EXPERIMENT_ID)

    assert experiment is not None
    assert experiment.prompt_name == "code-reviewer"
    assert experiment.status == "running"
    assert experiment.fallback_type == "version"
    assert experiment.fallback_version_id is not None
    assert len(variants) == 2
    assert {variant.version_number for variant in variants} == {1, 2}
    assert sum(variant.traffic_weight for variant in variants) == 100
    assert all(variant.experiment_id == experiment.id for variant in variants)


@pytest.mark.asyncio
async def test_experiment_repository_reset_restores_seeded_data():
    prompts = MockPromptRepository()
    repository = MockExperimentRepository(prompts)
    prompt = await prompts.get_prompt(SEED_PROJECT_ID, "code-reviewer")
    assert prompt is not None
    created = await repository.create_experiment(
        project_id=SEED_PROJECT_ID,
        prompt_id=prompt.id,
        prompt_name="code-reviewer",
        name="temporary-experiment",
        fallback_type="version",
        fallback_version_id=SEED_REVIEWER_V1_ID,
    )

    assert await repository.get_experiment(SEED_PROJECT_ID, created.id) is not None
    repository.reset()

    assert await repository.get_experiment(SEED_PROJECT_ID, created.id) is None
    assert (
        await repository.get_experiment(SEED_PROJECT_ID, SEED_EXPERIMENT_ID) is not None
    )
