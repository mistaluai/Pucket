from datetime import datetime, timezone
from typing import Any, Optional, cast
from uuid import UUID

from pydantic import ValidationError

from app.interfaces.services.evaluation_service import EvaluationServiceProtocol
from app.repositories.mock.evaluation_mock_repository import (
    MockEvaluationRepository,
    PayloadExpiredError,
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
from app.services.validators import validate_non_blank_str
from app.models.constants import VALID_RUN_SOURCES, VALID_RUN_STATUSES
from app.models.evaluation import EvaluationSchemaRecord, RunRecord


class EvaluationService(EvaluationServiceProtocol):
    """Business logic for evaluation schemas, runs, and run payloads."""

    def __init__(self, repository: MockEvaluationRepository) -> None:
        self._repository = repository

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _validate_project_id(project_id: str) -> str:
        return validate_non_blank_str(project_id, "Project ID")

    @staticmethod
    def _validate_uuid(value: UUID | str, field_name: str) -> UUID:
        if isinstance(value, UUID):
            return value
        try:
            return UUID(value)
        except (TypeError, ValueError, AttributeError) as exc:
            raise BadRequestError(f"{field_name} must be a valid UUID.") from exc

    @staticmethod
    def _validate_request(request: Any, model: type[Any], field_name: str) -> Any:
        try:
            return model.model_validate(request)
        except ValidationError as exc:
            raise BadRequestError(f"Invalid {field_name}.") from exc

    @staticmethod
    def _validate_limit(limit: int) -> int:
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 100
        ):
            raise BadRequestError("Limit must be between 1 and 100.")
        return limit

    @staticmethod
    def _validate_cursor(cursor: Optional[str]) -> Optional[str]:
        if cursor is not None and (not isinstance(cursor, str) or not cursor):
            raise BadRequestError("Cursor must be a non-empty string.")
        return cursor

    @staticmethod
    def _validate_fields(fields: Any) -> dict[str, Any]:
        if not isinstance(fields, dict):
            raise BadRequestError("Schema fields must be an object.")
        return fields

    @staticmethod
    def _validate_scores(scores: Any) -> Optional[dict[str, Any]]:
        if scores is None:
            return None
        if not isinstance(scores, dict):
            raise BadRequestError("Evaluation scores must be an object.")
        if any(not isinstance(key, str) or not key.strip() for key in scores):
            raise BadRequestError("Evaluation score names must be non-blank strings.")
        return scores

    @staticmethod
    def _validate_metric(value: Any, field_name: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise BadRequestError(f"{field_name} must be a non-negative integer.")
        return value

    @staticmethod
    def _validate_schema_version(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise BadRequestError(
                "Evaluation schema version must be a positive integer."
            )
        return value

    def _require_schema(
        self, project_id: str, schema_id: UUID
    ) -> EvaluationSchemaRecord:
        try:
            schema = self._repository.get_schema(schema_id)
        except KeyError as exc:
            raise NotFoundError(
                f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
            ) from exc
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
        if schema is None or schema.project_id != project_id:
            raise NotFoundError(
                f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
            )
        return schema

    def _require_run(self, project_id: str, run_id: UUID) -> RunRecord:
        try:
            run = self._repository.get_run(run_id)
        except KeyError as exc:
            raise NotFoundError(
                f"Run '{run_id}' not found in project '{project_id}'."
            ) from exc
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
        if run is None or run.project_id != project_id:
            raise NotFoundError(f"Run '{run_id}' not found in project '{project_id}'.")
        return run

    def _to_schema_response(
        self, schema: EvaluationSchemaRecord
    ) -> EvaluationSchemaResponse:
        try:
            latest_version = self._repository.get_schema_version(
                schema.id, schema.latest_version
            )
        except KeyError as exc:
            raise NotFoundError(
                f"Evaluation schema version {schema.latest_version} not found."
            ) from exc
        except ValueError as exc:
            raise BadRequestError(str(exc)) from exc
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

    async def create_schema(
        self, project_id: str, request: CreateEvaluationSchemaRequest
    ) -> EvaluationSchemaResponse:
        project_id = self._validate_project_id(project_id)
        request = self._validate_request(
            request, CreateEvaluationSchemaRequest, "schema request"
        )
        fields = self._validate_fields(request.fields)
        try:
            schema = self._repository.create_schema(project_id, request.name, fields)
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
        project_id = self._validate_project_id(project_id)
        if not isinstance(include_archived, bool):
            raise BadRequestError("include_archived must be a boolean.")
        cursor = self._validate_cursor(cursor)
        limit = self._validate_limit(limit)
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
        self, project_id: str, schema_id: UUID
    ) -> EvaluationSchemaResponse:
        project_id = self._validate_project_id(project_id)
        schema_id = self._validate_uuid(schema_id, "Schema ID")
        return self._to_schema_response(self._require_schema(project_id, schema_id))

    async def update_schema(
        self, project_id: str, schema_id: UUID, request: UpdateEvaluationSchemaRequest
    ) -> EvaluationSchemaResponse:
        project_id = self._validate_project_id(project_id)
        schema_id = self._validate_uuid(schema_id, "Schema ID")
        request = self._validate_request(
            request, UpdateEvaluationSchemaRequest, "schema update request"
        )
        if request.fields is not None:
            self._validate_fields(request.fields)
        schema = self._require_schema(project_id, schema_id)
        if schema.archived_at is not None:
            raise ConflictError(
                f"Cannot update archived evaluation schema '{schema_id}'."
            )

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
            except KeyError as exc:
                raise NotFoundError(str(exc)) from exc
        return self._to_schema_response(self._require_schema(project_id, schema_id))

    async def archive_schema(
        self, project_id: str, schema_id: UUID
    ) -> ArchiveEvaluationSchemaResponse:
        project_id = self._validate_project_id(project_id)
        schema_id = self._validate_uuid(schema_id, "Schema ID")
        self._require_schema(project_id, schema_id)
        try:
            archived = self._repository.update_schema(
                schema_id, archived_at=self._now()
            )
        except KeyError as exc:
            raise NotFoundError(
                f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
            ) from exc
        except ValueError as exc:
            raise ConflictError(str(exc)) from exc
        if archived is None:
            raise NotFoundError(
                f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
            )
        if archived.archived_at is None:
            raise RuntimeError(
                f"Repository returned an archived evaluation schema without archived_at: '{schema_id}'."
            )
        return ArchiveEvaluationSchemaResponse(
            status="archived",
            project_id=archived.project_id,
            schema_id=archived.id,
            archived_at=archived.archived_at,
        )

    async def restore_schema(
        self, project_id: str, schema_id: UUID
    ) -> EvaluationSchemaResponse:
        project_id = self._validate_project_id(project_id)
        schema_id = self._validate_uuid(schema_id, "Schema ID")
        self._require_schema(project_id, schema_id)
        try:
            restored = self._repository.restore_schema(schema_id)
        except KeyError as exc:
            raise NotFoundError(
                f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
            ) from exc
        except ValueError as exc:
            raise ConflictError(str(exc)) from exc
        if restored is None:
            raise NotFoundError(
                f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
            )
        return self._to_schema_response(restored)

    async def create_run(
        self, project_id: str, request: CreateRunRequest
    ) -> RunResponse:
        project_id = self._validate_project_id(project_id)
        request = self._validate_request(request, CreateRunRequest, "run request")
        self._validate_metric(request.latency_ms, "Latency")
        self._validate_metric(request.input_tokens, "Input tokens")
        self._validate_metric(request.output_tokens, "Output tokens")
        self._validate_metric(request.cost_micros, "Cost")
        scores = self._validate_scores(request.eval_scores)
        if not isinstance(request.input_variables, dict):
            raise BadRequestError("Input variables must be an object.")

        if request.evaluation_schema_id is not None:
            schema_id = self._validate_uuid(
                request.evaluation_schema_id, "Evaluation schema ID"
            )
            schema = self._require_schema(project_id, schema_id)
            if schema.archived_at is not None:
                raise ConflictError(
                    f"Cannot record runs using archived evaluation schema '{schema.id}'."
                )
            if request.evaluation_schema_version is not None:
                schema_version = self._validate_schema_version(
                    request.evaluation_schema_version
                )
                try:
                    version = self._repository.get_schema_version(
                        schema.id, schema_version
                    )
                except KeyError as exc:
                    raise NotFoundError(
                        f"Evaluation schema version {schema_version} not found."
                    ) from exc
                except ValueError as exc:
                    raise BadRequestError(str(exc)) from exc
                if version is None:
                    raise NotFoundError(
                        f"Evaluation schema version {schema_version} not found."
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
                eval_scores=scores,
                input_variables=request.input_variables,
                raw_output=request.raw_output,
            )
        except KeyError as exc:
            raise NotFoundError(str(exc)) from exc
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
        project_id = self._validate_project_id(project_id)
        if prompt_name is not None:
            prompt_name = validate_non_blank_str(prompt_name, "Prompt name")
        if prompt_version_id is not None:
            prompt_version_id = validate_non_blank_str(
                prompt_version_id, "Prompt version ID"
            )
        if model is not None:
            model = validate_non_blank_str(model, "Model")
        if status is not None and status not in VALID_RUN_STATUSES:
            raise BadRequestError(f"Invalid run status '{status}'.")
        if source is not None and source not in VALID_RUN_SOURCES:
            raise BadRequestError(f"Invalid run source '{source}'.")
        if evaluation_schema_id is not None:
            evaluation_schema_id = self._validate_uuid(
                evaluation_schema_id, "Evaluation schema ID"
            )
            self._require_schema(project_id, evaluation_schema_id)
        cursor = self._validate_cursor(cursor)
        limit = self._validate_limit(limit)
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

    async def get_run(self, project_id: str, run_id: UUID) -> RunResponse:
        project_id = self._validate_project_id(project_id)
        run_id = self._validate_uuid(run_id, "Run ID")
        return self._to_run_response(self._require_run(project_id, run_id))

    async def get_run_payload(
        self, project_id: str, run_id: UUID
    ) -> RunPayloadResponse:
        project_id = self._validate_project_id(project_id)
        run_id = self._validate_uuid(run_id, "Run ID")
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
