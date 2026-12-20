from datetime import datetime, timezone
from typing import Optional, cast
from uuid import UUID

from app.interfaces.services.evaluation_service import EvaluationServiceProtocol
from app.repositories.mock.evaluation_mock_repository import (
    EvaluationSchemaRecord,
    MockEvaluationRepository,
    PayloadExpiredError,
    RunRecord,
)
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
from app.services.errors import BadRequestError, ConflictError, GoneError, NotFoundError


class EvaluationService(EvaluationServiceProtocol):
    """Service layer managing evaluation schemas, runs, and payloads."""

    def __init__(self, repository: MockEvaluationRepository) -> None:
        self._repository = repository

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def _require_schema(
        self, project_id: str, schema_id: UUID
    ) -> EvaluationSchemaRecord:
        """Ensure the evaluation schema exists and belongs to the given project."""
        schema = self._repository.get_schema(schema_id)
        if schema is None or schema.project_id != project_id:
            raise NotFoundError(
                f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
            )
        return schema

    def _require_run(self, project_id: str, run_id: UUID) -> RunRecord:
        """Ensure the run exists and belongs to the given project."""
        run = self._repository.get_run(run_id)
        if run is None or run.project_id != project_id:
            raise NotFoundError(f"Run '{run_id}' not found in project '{project_id}'.")
        return run

    def _to_schema_response(
        self, schema: EvaluationSchemaRecord
    ) -> EvaluationSchemaResponse:
        latest_version = self._repository.get_schema_version(
            schema.id, schema.latest_version
        )
        return EvaluationSchemaResponse(
            id=schema.id,
            project_id=schema.project_id,
            name=schema.name,
            latest_version=schema.latest_version,
            fields=latest_version.fields if latest_version is not None else {},
            created_at=schema.created_at,
            updated_at=schema.updated_at,
            archived_at=schema.archived_at,
        )

    @staticmethod
    def _to_run_response(run: RunRecord) -> RunResponse:
        return RunResponse(
            id=run.id,
            created_at=run.created_at,
            project_id=run.project_id,
            prompt_version_id=run.prompt_version_id,
            evaluation_schema_id=run.evaluation_schema_id,
            evaluation_schema_version=run.evaluation_schema_version,
            api_key_id=run.api_key_id,
            source=cast(RunSource, run.source),
            status=cast(RunStatus, run.status),
            error_code=run.error_code,
            model=run.model,
            latency_ms=run.latency_ms,
            input_tokens=run.input_tokens,
            output_tokens=run.output_tokens,
            cost_micros=run.cost_micros,
            eval_scores=run.eval_scores,
        )

    # --- Evaluation Schemas ---

    async def create_schema(
        self,
        project_id: str,
        request: CreateEvaluationSchemaRequest,
    ) -> EvaluationSchemaResponse:
        try:
            schema = self._repository.create_schema(
                project_id=project_id,
                name=request.name,
                fields=request.fields,
            )
        except ValueError as exc:
            raise ConflictError(str(exc)) from exc

        return self._to_schema_response(schema)

    async def list_schemas(
        self,
        project_id: str,
        include_archived: bool = False,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[EvaluationSchemaResponse]:
        try:
            schemas, next_cursor = self._repository.list_schemas(
                project_id=project_id,
                include_archived=include_archived,
                cursor=cursor,
                limit=limit,
            )
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc

        return CursorPaginatedResponse(
            items=[self._to_schema_response(schema) for schema in schemas],
            next_cursor=next_cursor,
        )

    async def get_schema(
        self,
        project_id: str,
        schema_id: UUID,
    ) -> EvaluationSchemaResponse:
        schema = self._require_schema(project_id, schema_id)
        return self._to_schema_response(schema)

    async def update_schema(
        self,
        project_id: str,
        schema_id: UUID,
        request: UpdateEvaluationSchemaRequest,
    ) -> EvaluationSchemaResponse:
        schema = self._require_schema(project_id, schema_id)
        if schema.archived_at is not None:
            raise ConflictError(
                f"Cannot update archived evaluation schema '{schema_id}'."
            )

        # Rename first so a duplicate-name conflict does not create an orphan version.
        if request.name is not None:
            try:
                self._repository.update_schema(schema_id, name=request.name)
            except ValueError as exc:
                raise ConflictError(str(exc)) from exc

        if request.fields is not None:
            try:
                self._repository.create_schema_version(schema_id, request.fields)
            except ValueError as exc:
                raise ConflictError(str(exc)) from exc

        updated = self._require_schema(project_id, schema_id)
        return self._to_schema_response(updated)

    async def archive_schema(
        self,
        project_id: str,
        schema_id: UUID,
    ) -> ArchiveEvaluationSchemaResponse:
        self._require_schema(project_id, schema_id)
        archived = self._repository.update_schema(schema_id, archived_at=self._now())
        assert archived is not None and archived.archived_at is not None

        return ArchiveEvaluationSchemaResponse(
            status="archived",
            project_id=archived.project_id,
            schema_id=archived.id,
            archived_at=archived.archived_at,
        )

    async def restore_schema(
        self,
        project_id: str,
        schema_id: UUID,
    ) -> EvaluationSchemaResponse:
        self._require_schema(project_id, schema_id)
        restored = self._repository.restore_schema(schema_id)
        assert restored is not None
        return self._to_schema_response(restored)

    # --- Runs & Payloads ---

    async def create_run(
        self,
        project_id: str,
        request: CreateRunRequest,
    ) -> RunResponse:
        if request.evaluation_schema_id is not None:
            schema = self._require_schema(project_id, request.evaluation_schema_id)
            if schema.archived_at is not None:
                raise ConflictError(
                    f"Cannot record runs using archived evaluation schema '{schema.id}'."
                )

        try:
            run = self._repository.create_run(
                project_id=project_id,
                prompt_version_id=request.prompt_version_id,
                source=request.source,
                status=request.status,
                model=request.model,
                latency_ms=request.latency_ms,
                input_tokens=request.input_tokens,
                output_tokens=request.output_tokens,
                cost_micros=request.cost_micros,
                evaluation_schema_id=request.evaluation_schema_id,
                evaluation_schema_version=request.evaluation_schema_version,
                api_key_id=request.api_key_id,
                error_code=request.error_code,
                eval_scores=request.eval_scores,
                input_variables=request.input_variables,
                raw_output=request.raw_output,
            )
        except KeyError as exc:
            message = exc.args[0] if exc.args else str(exc)
            raise NotFoundError(message) from exc
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc

        return self._to_run_response(run)

    async def list_runs(
        self,
        project_id: str,
        *,
        prompt_name: Optional[str] = None,
        prompt_version_id: Optional[str] = None,
        status: Optional[RunStatus] = None,
        source: Optional[RunSource] = None,
        model: Optional[str] = None,
        evaluation_schema_id: Optional[UUID] = None,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[RunResponse]:
        try:
            runs, next_cursor = self._repository.list_runs(
                project_id=project_id,
                prompt_name=prompt_name,
                prompt_version_id=prompt_version_id,
                status=status,
                source=source,
                model=model,
                evaluation_schema_id=evaluation_schema_id,
                cursor=cursor,
                limit=limit,
            )
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc

        return CursorPaginatedResponse(
            items=[self._to_run_response(run) for run in runs],
            next_cursor=next_cursor,
        )

    async def get_run(
        self,
        project_id: str,
        run_id: UUID,
    ) -> RunResponse:
        run = self._require_run(project_id, run_id)
        return self._to_run_response(run)

    async def get_run_payload(
        self,
        project_id: str,
        run_id: UUID,
    ) -> RunPayloadResponse:
        self._require_run(project_id, run_id)

        try:
            payload = self._repository.get_run_payload(run_id)
        except PayloadExpiredError as exc:
            raise GoneError(str(exc)) from exc

        if payload is None:
            raise NotFoundError(
                f"Payload for run '{run_id}' not found in project '{project_id}'."
            )

        return RunPayloadResponse(
            run_id=payload.run_id,
            created_at=payload.created_at,
            input_variables=payload.input_variables,
            raw_output=payload.raw_output,
        )
