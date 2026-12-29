from typing import Protocol
from uuid import UUID

from app.schemas.common import CursorPaginatedResponse
from app.schemas.experiments import (
    CreateExperimentRequest,
    ExperimentResponse,
    ExperimentStatusRequest,
    ResolvedPromptResponse,
)


class ExperimentServiceProtocol(Protocol):
    async def create_experiment(
        self, project_id: UUID, request: CreateExperimentRequest
    ) -> ExperimentResponse: ...

    async def get_experiment(
        self, project_id: UUID, experiment_id: UUID
    ) -> ExperimentResponse: ...

    async def list_experiments(
        self,
        project_id: UUID,
        *,
        cursor: str | None = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[ExperimentResponse]: ...

    async def update_status(
        self,
        project_id: UUID,
        experiment_id: UUID,
        request: ExperimentStatusRequest,
    ) -> ExperimentResponse: ...

    async def resolve(
        self,
        project_id: UUID,
        experiment_id: UUID,
        assignment_key: str,
    ) -> ResolvedPromptResponse: ...
