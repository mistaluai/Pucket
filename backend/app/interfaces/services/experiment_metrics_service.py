from typing import Protocol
from uuid import UUID

from app.schemas.experiments import ExperimentMetricsResponse


class ExperimentMetricsServiceProtocol(Protocol):
    async def get_metrics(
        self, project_id: UUID, experiment_id: UUID
    ) -> ExperimentMetricsResponse: ...
