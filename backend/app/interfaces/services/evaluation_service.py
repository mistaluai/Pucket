from typing import Optional, Protocol
from uuid import UUID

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


class EvaluationServiceProtocol(Protocol):
    """Protocol defining evaluation schema and prompt run operations."""

    async def create_schema(
        self,
        project_id: UUID,
        request: CreateEvaluationSchemaRequest,
    ) -> EvaluationSchemaResponse: ...

    async def list_schemas(
        self,
        project_id: UUID,
        include_archived: bool = False,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[EvaluationSchemaResponse]: ...

    async def get_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
    ) -> EvaluationSchemaResponse: ...

    async def update_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
        request: UpdateEvaluationSchemaRequest,
    ) -> EvaluationSchemaResponse: ...

    async def archive_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
    ) -> ArchiveEvaluationSchemaResponse: ...

    async def restore_schema(
        self,
        project_id: UUID,
        schema_id: UUID,
    ) -> EvaluationSchemaResponse: ...

    async def create_run(
        self,
        project_id: UUID,
        request: CreateRunRequest,
        *,
        context: ExecutionContext | None = None,
        idempotency_key: Optional[str] = None,
    ) -> RunResponse: ...

    async def record_run(
        self,
        project_id: UUID,
        request: CreateRunRequest,
        *,
        context: ExecutionContext | None = None,
        idempotency_key: Optional[str] = None,
    ) -> tuple[RunResponse, bool]: ...

    async def list_runs(
        self,
        project_id: UUID,
        *,
        prompt_name: Optional[str] = None,
        prompt_version_id: Optional[UUID] = None,
        experiment_id: Optional[UUID] = None,
        status: Optional[RunStatus] = None,
        source: Optional[RunSource] = None,
        model: Optional[str] = None,
        evaluation_schema_id: Optional[UUID] = None,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[RunResponse]: ...

    async def get_run(
        self,
        project_id: UUID,
        run_id: UUID,
    ) -> RunResponse: ...

    async def get_run_payload(
        self,
        project_id: UUID,
        run_id: UUID,
    ) -> RunPayloadResponse: ...
