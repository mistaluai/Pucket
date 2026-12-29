from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status as http_status

from app.core.dependencies import (
    get_evaluation_service,
    require_execution_context,
    require_project_role,
)
from app.interfaces.services.evaluation_service import EvaluationServiceProtocol
from app.models.context import ExecutionContext
from app.schemas.common import CursorPaginatedResponse
from app.schemas.evaluations import (
    ArchiveEvaluationSchemaResponse,
    CreateEvaluationSchemaRequest,
    CreateRunRequest,
    EvaluationSchemaResponse,
    RunPayloadResponse,
    RunResponse,
    RunSource,
    RunStatus,
    UpdateEvaluationSchemaRequest,
)
from app.schemas.projects import ProjectRole
from app.routers.params import OptionalNonBlankQuery

router = APIRouter(
    prefix="/projects/{project_id}",
    tags=["evaluations"],
)


# --- Evaluation Schemas ---


@router.post(
    "/evaluation-schemas",
    response_model=EvaluationSchemaResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Create an evaluation schema",
    description="Creates a new evaluation schema with its initial version (v1).",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def create_evaluation_schema(
    project_id: UUID,
    body: CreateEvaluationSchemaRequest,
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> EvaluationSchemaResponse:
    return await service.create_schema(project_id=project_id, request=body)


@router.get(
    "/evaluation-schemas",
    response_model=CursorPaginatedResponse[EvaluationSchemaResponse],
    status_code=http_status.HTTP_200_OK,
    summary="List evaluation schemas",
    description="Returns cursor-paginated evaluation schemas for a project.",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def list_evaluation_schemas(
    project_id: UUID,
    include_archived: bool = Query(default=False),
    cursor: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> CursorPaginatedResponse[EvaluationSchemaResponse]:
    return await service.list_schemas(
        project_id=project_id,
        include_archived=include_archived,
        cursor=cursor,
        limit=limit,
    )


@router.get(
    "/evaluation-schemas/{schema_id}",
    response_model=EvaluationSchemaResponse,
    status_code=http_status.HTTP_200_OK,
    summary="Get an evaluation schema",
    description="Retrieves an evaluation schema along with its latest fields definition.",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def get_evaluation_schema(
    project_id: UUID,
    schema_id: UUID,
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> EvaluationSchemaResponse:
    return await service.get_schema(project_id=project_id, schema_id=schema_id)


@router.patch(
    "/evaluation-schemas/{schema_id}",
    response_model=EvaluationSchemaResponse,
    status_code=http_status.HTTP_200_OK,
    summary="Update an evaluation schema",
    description=(
        "Renames an evaluation schema and/or updates its fields "
        "(internally creating a new immutable schema version)."
    ),
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def update_evaluation_schema(
    project_id: UUID,
    schema_id: UUID,
    body: UpdateEvaluationSchemaRequest,
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> EvaluationSchemaResponse:
    return await service.update_schema(
        project_id=project_id,
        schema_id=schema_id,
        request=body,
    )


@router.delete(
    "/evaluation-schemas/{schema_id}",
    response_model=ArchiveEvaluationSchemaResponse,
    status_code=http_status.HTTP_200_OK,
    summary="Archive an evaluation schema",
    description="Soft-deletes an evaluation schema so historical runs stay intact.",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def archive_evaluation_schema(
    project_id: UUID,
    schema_id: UUID,
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> ArchiveEvaluationSchemaResponse:
    return await service.archive_schema(project_id=project_id, schema_id=schema_id)


@router.post(
    "/evaluation-schemas/{schema_id}/restore",
    response_model=EvaluationSchemaResponse,
    status_code=http_status.HTTP_200_OK,
    summary="Restore an archived evaluation schema",
    description=(
        "Clears archived_at so an archived evaluation schema can be updated "
        "and used for new runs again."
    ),
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def restore_evaluation_schema(
    project_id: UUID,
    schema_id: UUID,
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> EvaluationSchemaResponse:
    return await service.restore_schema(project_id=project_id, schema_id=schema_id)


# --- Runs & Payloads ---


@router.post(
    "/runs",
    response_model=RunResponse,
    status_code=http_status.HTTP_201_CREATED,
    summary="Record a prompt run",
    description="Records a prompt execution's metrics, optional eval scores, and payload.",
)
async def create_run(
    project_id: UUID,
    body: CreateRunRequest,
    response: Response,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    context: ExecutionContext = Depends(require_execution_context),
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> RunResponse:
    run, created = await service.record_run(
        project_id=project_id,
        request=body,
        context=context,
        idempotency_key=idempotency_key,
    )
    if not created:
        response.status_code = http_status.HTTP_200_OK
        response.headers["Idempotent-Replay"] = "true"
    return run


@router.get(
    "/runs",
    response_model=CursorPaginatedResponse[RunResponse],
    status_code=http_status.HTTP_200_OK,
    summary="List prompt runs",
    description="Returns cursor-paginated prompt runs with optional filters.",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def list_runs(
    project_id: UUID,
    prompt_name: OptionalNonBlankQuery = None,
    prompt_version_id: Optional[UUID] = Query(default=None),
    experiment_id: Optional[UUID] = Query(default=None),
    status: Optional[RunStatus] = Query(default=None),
    source: Optional[RunSource] = Query(default=None),
    model: OptionalNonBlankQuery = None,
    evaluation_schema_id: Optional[UUID] = Query(default=None),
    cursor: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> CursorPaginatedResponse[RunResponse]:
    return await service.list_runs(
        project_id=project_id,
        prompt_name=prompt_name,
        prompt_version_id=prompt_version_id,
        experiment_id=experiment_id,
        status=status,
        source=source,
        model=model,
        evaluation_schema_id=evaluation_schema_id,
        cursor=cursor,
        limit=limit,
    )


@router.get(
    "/runs/{run_id}",
    response_model=RunResponse,
    status_code=http_status.HTTP_200_OK,
    summary="Get a prompt run",
    description="Retrieves slim run metrics and evaluation scores without the heavy payload.",
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def get_run(
    project_id: UUID,
    run_id: UUID,
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> RunResponse:
    return await service.get_run(project_id=project_id, run_id=run_id)


@router.get(
    "/runs/{run_id}/payload",
    response_model=RunPayloadResponse,
    status_code=http_status.HTTP_200_OK,
    summary="Get a run's payload",
    description=(
        "Retrieves input_variables and raw_output for a run. "
        "Returns 410 Gone if the payload has expired past retention."
    ),
    dependencies=[Depends(require_project_role(ProjectRole.COLLABORATOR))],
)
async def get_run_payload(
    project_id: UUID,
    run_id: UUID,
    service: EvaluationServiceProtocol = Depends(get_evaluation_service),
) -> RunPayloadResponse:
    return await service.get_run_payload(project_id=project_id, run_id=run_id)
