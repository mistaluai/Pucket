from collections import defaultdict
import logging
from uuid import UUID

from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.services.experiment_metrics_service import (
    ExperimentMetricsServiceProtocol,
)
from app.schemas.experiments import (
    ExperimentMetricsResponse,
    ExperimentVariantMetricsResponse,
    NumericAggregateResponse,
)
from app.services.errors import NotFoundError
from app.services.validators import validate_uuid

logger = logging.getLogger(__name__)


class ExperimentMetricsService(ExperimentMetricsServiceProtocol):
    """Computes descriptive aggregates without interpreting evaluation fields."""

    def __init__(self, uow: UnitOfWorkProtocol) -> None:
        self._uow = uow

    @staticmethod
    def _aggregate(values: list[int | float]) -> NumericAggregateResponse | None:
        if not values:
            return None
        return NumericAggregateResponse(
            count=len(values),
            average=sum(values) / len(values),
            minimum=float(min(values)),
            maximum=float(max(values)),
        )

    async def get_metrics(
        self, project_id: UUID, experiment_id: UUID
    ) -> ExperimentMetricsResponse:
        project_id = validate_uuid(project_id, "Project ID")
        experiment_id = validate_uuid(experiment_id, "Experiment ID")

        async with self._uow:
            experiment = await self._uow.experiments.get_experiment(
                project_id, experiment_id
            )
            if experiment is None:
                raise NotFoundError(
                    f"Experiment '{experiment_id}' not found in project '{project_id}'."
                )
            variants = await self._uow.experiments.get_variants(
                project_id, experiment_id
            )
            runs = []
            cursor = None
            while True:
                page, cursor = await self._uow.evaluations.list_runs(
                    project_id=project_id,
                    experiment_id=experiment_id,
                    cursor=cursor,
                    limit=100,
                )
                runs.extend(page)
                if cursor is None:
                    break

        runs_by_version = defaultdict(list)
        for run in runs:
            runs_by_version[run.prompt_version_id].append(run)

        responses = []
        for variant in variants:
            variant_runs = runs_by_version[variant.prompt_version_id]
            evaluation_values: dict[str, list[int | float]] = defaultdict(list)
            for run in variant_runs:
                if run.eval_scores is None:
                    continue
                for name, value in run.eval_scores.items():
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        continue
                    evaluation_values[name].append(value)
            responses.append(
                ExperimentVariantMetricsResponse(
                    variant_id=variant.id,
                    variant_key=variant.key,
                    prompt_version_id=variant.prompt_version_id,
                    version_number=variant.version_number,
                    run_count=len(variant_runs),
                    success_count=sum(run.status == "success" for run in variant_runs),
                    error_count=sum(run.status == "error" for run in variant_runs),
                    timeout_count=sum(run.status == "timeout" for run in variant_runs),
                    latency_ms=self._aggregate(
                        [run.latency_ms for run in variant_runs]
                    ),
                    input_tokens=self._aggregate(
                        [run.input_tokens for run in variant_runs]
                    ),
                    output_tokens=self._aggregate(
                        [run.output_tokens for run in variant_runs]
                    ),
                    cost_micros=self._aggregate(
                        [run.cost_micros for run in variant_runs]
                    ),
                    evaluation_scores={
                        name: agg
                        for name, values in evaluation_values.items()
                        if (agg := self._aggregate(values)) is not None
                    },
                )
            )
        response = ExperimentMetricsResponse(
            experiment_id=experiment_id,
            variants=responses,
        )
        logger.info(
            "Prompt experiment metrics calculated: project_id=%s experiment_id=%s runs=%s variants=%s",
            project_id,
            experiment_id,
            sum(variant.run_count for variant in response.variants),
            len(response.variants),
        )
        return response
