from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.dependencies import (
    get_experiment_metrics_service,
    get_experiment_service,
    require_project_role,
)
from app.interfaces.services.experiment_metrics_service import (
    ExperimentMetricsServiceProtocol,
)
from app.interfaces.services.experiment_service import ExperimentServiceProtocol
from app.schemas.common import CursorPaginatedResponse
from app.schemas.experiments import (
    CreateExperimentRequest,
    ExperimentMetricsResponse,
    ExperimentResponse,
    ExperimentStatusRequest,
    ResolveExperimentRequest,
    ResolvedPromptResponse,
)
from app.schemas.projects import ProjectRole

router = APIRouter(
    prefix="/projects/{project_id}/experiments",
    tags=["experiments"],
)


@router.post(
    "",
    response_model=ExperimentResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def create_experiment(
    project_id: UUID,
    request: CreateExperimentRequest,
    service: ExperimentServiceProtocol = Depends(get_experiment_service),
) -> ExperimentResponse:
    return await service.create_experiment(project_id, request)


@router.get(
    "",
    response_model=CursorPaginatedResponse[ExperimentResponse],
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def list_experiments(
    project_id: UUID,
    cursor: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    service: ExperimentServiceProtocol = Depends(get_experiment_service),
) -> CursorPaginatedResponse[ExperimentResponse]:
    return await service.list_experiments(project_id, cursor=cursor, limit=limit)


@router.get(
    "/{experiment_id}",
    response_model=ExperimentResponse,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def get_experiment(
    project_id: UUID,
    experiment_id: UUID,
    service: ExperimentServiceProtocol = Depends(get_experiment_service),
) -> ExperimentResponse:
    return await service.get_experiment(project_id, experiment_id)


@router.patch(
    "/{experiment_id}/status",
    response_model=ExperimentResponse,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def update_experiment_status(
    project_id: UUID,
    experiment_id: UUID,
    request: ExperimentStatusRequest,
    service: ExperimentServiceProtocol = Depends(get_experiment_service),
) -> ExperimentResponse:
    return await service.update_status(project_id, experiment_id, request)


@router.post(
    "/{experiment_id}/resolve",
    response_model=ResolvedPromptResponse,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def resolve_experiment(
    project_id: UUID,
    experiment_id: UUID,
    request: ResolveExperimentRequest,
    service: ExperimentServiceProtocol = Depends(get_experiment_service),
) -> ResolvedPromptResponse:
    return await service.resolve(project_id, experiment_id, request.assignment_key)


@router.get(
    "/{experiment_id}/metrics",
    response_model=ExperimentMetricsResponse,
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def get_experiment_metrics(
    project_id: UUID,
    experiment_id: UUID,
    service: ExperimentMetricsServiceProtocol = Depends(get_experiment_metrics_service),
) -> ExperimentMetricsResponse:
    return await service.get_metrics(project_id, experiment_id)
