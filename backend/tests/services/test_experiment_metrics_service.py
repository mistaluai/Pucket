import pytest

from app.repositories.mock.evaluation_mock_repository import (
    MockEvaluationRepository,
    SEED_EVALUATION_SCHEMA_ID,
)
from app.repositories.mock.experiment_mock_repository import (
    MockExperimentRepository,
    SEED_EXPERIMENT_ID,
)
from app.repositories.mock.prompt_mock_repository import (
    MockPromptRepository,
    SEED_REVIEWER_V1_ID,
    SEED_REVIEWER_V2_ID,
)
from app.repositories.mock.project_mock_repository import SEED_PROJECT_ID
from app.repositories.mock.unit_of_work import MockUnitOfWork
from app.schemas.evaluations import CreateRunRequest
from app.services.errors import NotFoundError
from app.services.evaluation_service import EvaluationService
from app.services.experiment_metrics_service import ExperimentMetricsService


@pytest.mark.asyncio
async def test_metrics_aggregate_each_variant_and_ignore_non_numeric_scores():
    prompts = MockPromptRepository()
    experiments = MockExperimentRepository(prompts)
    evaluations = MockEvaluationRepository(prompt_repository=prompts)
    uow = MockUnitOfWork(
        prompts=prompts, experiments=experiments, evaluations=evaluations
    )
    evaluation_service = EvaluationService(uow)

    await evaluation_service.create_run(
        SEED_PROJECT_ID,
        CreateRunRequest(
            prompt_version_id=SEED_REVIEWER_V1_ID,
            experiment_id=SEED_EXPERIMENT_ID,
            source="sdk",
            status="success",
            model="gpt-4.1",
            latency_ms=100,
            input_tokens=10,
            output_tokens=20,
            cost_micros=30,
            evaluation_schema_id=SEED_EVALUATION_SCHEMA_ID,
            eval_scores={"quality": 0.8, "label": "good"},
        ),
    )
    await evaluation_service.create_run(
        SEED_PROJECT_ID,
        CreateRunRequest(
            prompt_version_id=SEED_REVIEWER_V1_ID,
            experiment_id=SEED_EXPERIMENT_ID,
            source="sdk",
            status="error",
            model="gpt-4.1",
            latency_ms=300,
        ),
    )
    await evaluation_service.create_run(
        SEED_PROJECT_ID,
        CreateRunRequest(
            prompt_version_id=SEED_REVIEWER_V2_ID,
            experiment_id=SEED_EXPERIMENT_ID,
            source="sdk",
            status="timeout",
            model="gpt-4.1",
            latency_ms=500,
        ),
    )

    metrics = await ExperimentMetricsService(uow).get_metrics(
        SEED_PROJECT_ID, SEED_EXPERIMENT_ID
    )
    control, treatment = metrics.variants
    assert control.run_count == 2
    assert control.success_count == 1
    assert control.error_count == 1
    assert control.timeout_count == 0
    assert control.latency_ms is not None
    assert control.latency_ms.average == 200
    assert control.evaluation_scores["quality"].average == 0.8
    assert "label" not in control.evaluation_scores
    assert treatment.run_count == 1
    assert treatment.timeout_count == 1


@pytest.mark.asyncio
async def test_metrics_include_zero_run_variants_and_log_summary(caplog):
    prompts = MockPromptRepository()
    experiments = MockExperimentRepository(prompts)
    evaluations = MockEvaluationRepository(prompt_repository=prompts)
    uow = MockUnitOfWork(
        prompts=prompts, experiments=experiments, evaluations=evaluations
    )
    with caplog.at_level("INFO", logger="app.services.experiment_metrics_service"):
        metrics = await ExperimentMetricsService(uow).get_metrics(
            SEED_PROJECT_ID, SEED_EXPERIMENT_ID
        )
    assert [variant.run_count for variant in metrics.variants] == [0, 0]
    assert any(
        record.getMessage().startswith("Prompt experiment metrics calculated:")
        for record in caplog.records
    )


@pytest.mark.asyncio
async def test_metrics_missing_experiment_is_not_found():
    prompts = MockPromptRepository()
    experiments = MockExperimentRepository(prompts)
    evaluations = MockEvaluationRepository(prompt_repository=prompts)
    service = ExperimentMetricsService(
        MockUnitOfWork(
            prompts=prompts, experiments=experiments, evaluations=evaluations
        )
    )
    with pytest.raises(NotFoundError):
        await service.get_metrics(SEED_PROJECT_ID, __import__("uuid").uuid4())
