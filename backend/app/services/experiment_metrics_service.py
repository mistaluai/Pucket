import logging
from uuid import UUID

from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.services.experiment_metrics_service import (
    ExperimentMetricsServiceProtocol,
)
from app.models.experiment import NumericAggregateRecord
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
    def _to_aggregate_response(
        record: NumericAggregateRecord | None,
    ) -> NumericAggregateResponse | None:
        if record is None:
            return None
        return NumericAggregateResponse(
            count=record.count,
            average=record.average,
            minimum=record.minimum,
            maximum=record.maximum,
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
            aggregates_by_version = (
                await self._uow.evaluations.aggregate_experiment_runs(
                    project_id=project_id,
                    experiment_id=experiment_id,
                )
            )

        responses = []
        for variant in variants:
            agg = aggregates_by_version.get(variant.prompt_version_id)
            if agg is None:
                responses.append(
                    ExperimentVariantMetricsResponse(
                        variant_id=variant.id,
                        variant_key=variant.key,
                        prompt_version_id=variant.prompt_version_id,
                        version_number=variant.version_number,
                        run_count=0,
                        success_count=0,
                        error_count=0,
                        timeout_count=0,
                    )
                )
            else:
                responses.append(
                    ExperimentVariantMetricsResponse(
                        variant_id=variant.id,
                        variant_key=variant.key,
                        prompt_version_id=variant.prompt_version_id,
                        version_number=variant.version_number,
                        run_count=agg.run_count,
                        success_count=agg.success_count,
                        error_count=agg.error_count,
                        timeout_count=agg.timeout_count,
                        latency_ms=self._to_aggregate_response(agg.latency_ms),
                        input_tokens=self._to_aggregate_response(agg.input_tokens),
                        output_tokens=self._to_aggregate_response(agg.output_tokens),
                        cost_micros=self._to_aggregate_response(agg.cost_micros),
                        evaluation_scores={
                            name: NumericAggregateResponse(
                                count=score.count,
                                average=score.average,
                                minimum=score.minimum,
                                maximum=score.maximum,
                            )
                            for name, score in agg.evaluation_scores.items()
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
