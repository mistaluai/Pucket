import copy
import hashlib
import json
import logging
from dataclasses import replace
from datetime import timedelta
from typing import Any, Optional, cast
from uuid import UUID

from app.interfaces.repositories.errors import DuplicateEntityError
from app.interfaces.repositories.unit_of_work import UnitOfWorkProtocol
from app.interfaces.security.auth_security import ClockProtocol
from app.interfaces.services.evaluation_service import EvaluationServiceProtocol
from app.models.constants import (
    MAX_IDEMPOTENCY_KEY_LENGTH,
    VALID_RUN_SOURCES,
    VALID_RUN_STATUSES,
)
from app.models.context import ExecutionContext
from app.models.evaluation import (
    EvaluationSchemaRecord,
    EvaluationSchemaVersionRecord,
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
from app.security.clock import SystemClock
from app.services.eval_score_validator import (
    validate_eval_schema_definition,
    validate_eval_scores_against_schema,
)
from app.services.errors import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    GoneError,
    NotFoundError,
)
from app.services.validators import (
    validate_non_blank_str,
    validate_positive_int,
    validate_uuid,
)

logger = logging.getLogger(__name__)


class EvaluationService(EvaluationServiceProtocol):
    """Business logic for evaluation schemas, runs, and run payloads."""

    def __init__(
        self,
        uow: UnitOfWorkProtocol,
        clock: ClockProtocol | None = None,
        payload_retention: timedelta = timedelta(days=30),
    ) -> None:
        self._uow = uow
        self._clock: ClockProtocol = clock or SystemClock()
        self._payload_retention = payload_retention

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
    def _validate_schema_version(value: Any) -> int:
        return validate_positive_int(value, "Evaluation schema version")

    @staticmethod
    def _validate_idempotency_key(value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise BadRequestError(
                "Idempotency-Key must be a string.",
                code="INVALID_IDEMPOTENCY_KEY",
            )
        if any(not (32 <= ord(ch) <= 126) for ch in value):
            raise BadRequestError(
                "Idempotency-Key must contain only printable ASCII characters.",
                code="INVALID_IDEMPOTENCY_KEY",
            )
        cleaned = value.strip()
        if not cleaned:
            raise BadRequestError(
                "Idempotency-Key cannot be blank.",
                code="INVALID_IDEMPOTENCY_KEY",
            )
        if len(cleaned) > MAX_IDEMPOTENCY_KEY_LENGTH:
            raise BadRequestError(
                f"Idempotency-Key must be at most {MAX_IDEMPOTENCY_KEY_LENGTH} characters.",
                code="INVALID_IDEMPOTENCY_KEY",
            )
        return cleaned

    @staticmethod
    def _hash_run_request(request: CreateRunRequest) -> str:
        """Compute a canonical SHA-256 fingerprint for idempotency conflict checks."""
        canonical = json.dumps(
            request.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _resolve_idempotent_replay(
        existing: RunRecord,
        stored_hash: Optional[str],
        request_hash: str,
        project_id: UUID,
    ) -> RunResponse:
        if stored_hash is not None and stored_hash != request_hash:
            logger.warning(
                "Idempotency key reused with different payload: project_id=%s run_id=%s",
                project_id,
                existing.id,
            )
            raise ConflictError(
                "Idempotency-Key was already used with a different request payload.",
                code="IDEMPOTENCY_KEY_PAYLOAD_MISMATCH",
            )
        return EvaluationService._to_run_response(existing)

    @staticmethod
    def _json_values_equal(left: Any, right: Any) -> bool:
        """Compare JSON-like values while distinguishing bool from int/float."""
        if isinstance(left, bool) or isinstance(right, bool):
            return type(left) is type(right) and left == right
        if isinstance(left, dict) and isinstance(right, dict):
            if left.keys() != right.keys():
                return False
            return all(
                EvaluationService._json_values_equal(left[k], right[k]) for k in left
            )
        if isinstance(left, list) and isinstance(right, list):
            if len(left) != len(right):
                return False
            return all(
                EvaluationService._json_values_equal(a, b) for a, b in zip(left, right)
            )
        return bool(left == right)

    async def _require_schema(
        self, project_id: UUID, schema_id: UUID
    ) -> EvaluationSchemaRecord:
        schema = await self._uow.evaluations.get_schema(project_id, schema_id)
        if schema is None or schema.project_id != project_id:
            raise NotFoundError(
                f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
            )
        return schema

    async def _require_run(self, project_id: UUID, run_id: UUID) -> RunRecord:
        run = await self._uow.evaluations.get_run(project_id, run_id)
        if run is None or run.project_id != project_id:
            raise NotFoundError(f"Run '{run_id}' not found in project '{project_id}'.")
        return run

    @staticmethod
    def _build_schema_response(
        schema: EvaluationSchemaRecord,
        latest_version: EvaluationSchemaVersionRecord | None,
    ) -> EvaluationSchemaResponse:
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

    async def _to_schema_response(
        self, schema: EvaluationSchemaRecord
    ) -> EvaluationSchemaResponse:
        latest_version = await self._uow.evaluations.get_schema_version(
            schema.project_id, schema.id, schema.latest_version
        )
        return self._build_schema_response(schema, latest_version)

    @staticmethod
    def _to_run_response(run: RunRecord) -> RunResponse:
        return RunResponse(
            id=run.id,
            created_at=run.created_at,
            project_id=run.project_id,
            prompt_version_id=run.prompt_version_id,
            experiment_id=run.experiment_id,
            evaluation_schema_id=run.evaluation_schema_id,
            evaluation_schema_version=run.evaluation_schema_version,
            api_key_id=run.api_key_id,
            user_id=run.user_id,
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
        self, project_id: UUID, request: CreateEvaluationSchemaRequest
    ) -> EvaluationSchemaResponse:
        project_id = validate_uuid(project_id, "Project ID")
        validate_eval_schema_definition(request.fields)

        async with self._uow:
            try:
                schema = await self._uow.evaluations.create_schema(
                    project_id,
                    request.name,
                    request.fields,
                    created_at=self._clock.now(),
                )
            except DuplicateEntityError as exc:
                raise ConflictError(
                    f"Evaluation schema '{request.name}' already exists in project '{project_id}'."
                ) from exc

        logger.info(
            "Evaluation schema created: project_id=%s schema_id=%s version=%s",
            project_id,
            schema.id,
            schema.latest_version,
        )
        return EvaluationSchemaResponse(
            id=schema.id,
            project_id=schema.project_id,
            name=schema.name,
            latest_version=schema.latest_version,
            fields=copy.deepcopy(request.fields),
            created_at=schema.created_at,
            updated_at=schema.updated_at,
            archived_at=schema.archived_at,
        )

    async def list_schemas(
        self,
        project_id: UUID,
        include_archived: bool = False,
        cursor: Optional[str] = None,
        limit: int = 50,
    ) -> CursorPaginatedResponse[EvaluationSchemaResponse]:
        project_id = validate_uuid(project_id, "Project ID")
        if not isinstance(include_archived, bool):
            raise BadRequestError("include_archived must be a boolean.")
        cursor = self._validate_cursor(cursor)
        limit = self._validate_limit(limit)

        async with self._uow:
            try:
                schemas, next_cursor = await self._uow.evaluations.list_schemas(
                    project_id=project_id,
                    include_archived=include_archived,
                    cursor=cursor,
                    limit=limit,
                )
            except ValueError as exc:
                raise BadRequestError(str(exc)) from exc
            versions_by_schema = (
                await self._uow.evaluations.get_latest_schema_versions(
                    project_id=project_id,
                    schema_ids=[schema.id for schema in schemas],
                )
                if schemas
                else {}
            )

        return CursorPaginatedResponse(
            items=[
                self._build_schema_response(schema, versions_by_schema.get(schema.id))
                for schema in schemas
            ],
            next_cursor=next_cursor,
        )

    async def get_schema(
        self, project_id: UUID, schema_id: UUID
    ) -> EvaluationSchemaResponse:
        project_id = validate_uuid(project_id, "Project ID")
        schema_id = validate_uuid(schema_id, "Schema ID")

        async with self._uow:
            schema = await self._require_schema(project_id, schema_id)
            return await self._to_schema_response(schema)

    async def update_schema(
        self, project_id: UUID, schema_id: UUID, request: UpdateEvaluationSchemaRequest
    ) -> EvaluationSchemaResponse:
        project_id = validate_uuid(project_id, "Project ID")
        schema_id = validate_uuid(schema_id, "Schema ID")
        if request.fields is not None:
            validate_eval_schema_definition(request.fields)

        async with self._uow:
            schema = await self._require_schema(project_id, schema_id)
            if schema.archived_at is not None:
                raise ConflictError(
                    f"Cannot update archived evaluation schema '{schema_id}'."
                )

            now = self._clock.now()
            if request.name is not None and request.name != schema.name:
                try:
                    updated = await self._uow.evaluations.update_schema(
                        project_id,
                        schema_id,
                        name=request.name,
                        updated_at=now,
                    )
                except DuplicateEntityError as exc:
                    raise ConflictError(
                        f"Evaluation schema '{request.name}' already exists in project '{project_id}'."
                    ) from exc
                if updated is None:
                    raise NotFoundError(
                        f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
                    )
                schema = updated

            current_version = await self._uow.evaluations.get_schema_version(
                project_id, schema_id, schema.latest_version
            )
            latest_version = current_version
            if request.fields is not None and (
                current_version is None
                or not self._json_values_equal(current_version.fields, request.fields)
            ):
                latest_version = await self._uow.evaluations.create_schema_version(
                    project_id,
                    schema_id,
                    request.fields,
                    created_at=now,
                )
                schema = replace(
                    schema,
                    latest_version=latest_version.version,
                    updated_at=latest_version.created_at,
                )

        logger.info(
            "Evaluation schema updated: project_id=%s schema_id=%s version=%s",
            project_id,
            schema_id,
            schema.latest_version,
        )
        return self._build_schema_response(schema, latest_version)

    async def archive_schema(
        self, project_id: UUID, schema_id: UUID
    ) -> ArchiveEvaluationSchemaResponse:
        project_id = validate_uuid(project_id, "Project ID")
        schema_id = validate_uuid(schema_id, "Schema ID")

        async with self._uow:
            await self._require_schema(project_id, schema_id)
            now = self._clock.now()
            archived = await self._uow.evaluations.update_schema(
                project_id,
                schema_id,
                archived_at=now,
                updated_at=now,
            )
            if archived is None:
                raise NotFoundError(
                    f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
                )
            if archived.archived_at is None:
                raise RuntimeError(
                    f"Repository returned an archived evaluation schema without archived_at: '{schema_id}'."
                )

        logger.info(
            "Evaluation schema archived: project_id=%s schema_id=%s",
            project_id,
            schema_id,
        )
        return ArchiveEvaluationSchemaResponse(
            status="archived",
            project_id=archived.project_id,
            schema_id=archived.id,
            archived_at=archived.archived_at,
        )

    async def restore_schema(
        self, project_id: UUID, schema_id: UUID
    ) -> EvaluationSchemaResponse:
        project_id = validate_uuid(project_id, "Project ID")
        schema_id = validate_uuid(schema_id, "Schema ID")

        async with self._uow:
            await self._require_schema(project_id, schema_id)
            restored = await self._uow.evaluations.restore_schema(
                project_id,
                schema_id,
                updated_at=self._clock.now(),
            )
            if restored is None:
                raise NotFoundError(
                    f"Evaluation schema '{schema_id}' not found in project '{project_id}'."
                )
            response = await self._to_schema_response(restored)
        logger.info(
            "Evaluation schema restored: project_id=%s schema_id=%s",
            project_id,
            schema_id,
        )
        return response

    async def create_run(
        self,
        project_id: UUID,
        request: CreateRunRequest,
        *,
        context: ExecutionContext | None = None,
        idempotency_key: Optional[str] = None,
    ) -> RunResponse:
        response, _ = await self.record_run(
            project_id=project_id,
            request=request,
            context=context,
            idempotency_key=idempotency_key,
        )
        return response

    async def record_run(
        self,
        project_id: UUID,
        request: CreateRunRequest,
        *,
        context: ExecutionContext | None = None,
        idempotency_key: Optional[str] = None,
    ) -> tuple[RunResponse, bool]:
        project_id = validate_uuid(project_id, "Project ID")
        if context is not None and context.project_id != project_id:
            raise ForbiddenError(
                "Execution context is not authorized for this project.",
                code="API_KEY_PROJECT_MISMATCH",
            )
        normalized_key = self._validate_idempotency_key(idempotency_key)
        request_hash = (
            self._hash_run_request(request) if normalized_key is not None else None
        )
        prompt_version_id = validate_uuid(
            request.prompt_version_id, "Prompt version ID"
        )
        experiment_id: UUID | None = None
        if request.experiment_id is not None:
            experiment_id = validate_uuid(request.experiment_id, "Experiment ID")

        schema_id: UUID | None = None
        schema_version: int | None = None
        if request.evaluation_schema_id is not None:
            schema_id = validate_uuid(
                request.evaluation_schema_id, "Evaluation schema ID"
            )
            if request.evaluation_schema_version is not None:
                schema_version = self._validate_schema_version(
                    request.evaluation_schema_version
                )

        async with self._uow:
            if normalized_key is not None and request_hash is not None:
                entry = await self._uow.evaluations.get_run_by_idempotency_key(
                    project_id, normalized_key
                )
                if entry is not None:
                    existing, stored_hash = entry
                    response = self._resolve_idempotent_replay(
                        existing, stored_hash, request_hash, project_id
                    )
                    logger.info(
                        "Prompt run idempotent replay: project_id=%s run_id=%s",
                        project_id,
                        existing.id,
                    )
                    return response, False

            prompt_version = await self._uow.prompts.get_prompt_version_by_id(
                project_id, prompt_version_id
            )
            if prompt_version is None:
                raise NotFoundError(
                    f"Prompt version '{prompt_version_id}' not found in project '{project_id}'."
                )

            if experiment_id is not None:
                experiment = await self._uow.experiments.get_experiment(
                    project_id, experiment_id
                )
                if experiment is None:
                    raise NotFoundError(
                        f"Experiment '{experiment_id}' not found in project '{project_id}'."
                    )
                if experiment.status != "running":
                    raise ConflictError(
                        "Runs can reference an experiment only while it is running."
                    )
                variants = await self._uow.experiments.get_variants(
                    project_id, experiment_id
                )
                if not any(
                    variant.prompt_version_id == prompt_version_id
                    for variant in variants
                ):
                    raise BadRequestError(
                        "Prompt version is not a variant of the supplied experiment."
                    )

            resolved_version: int | None = None
            if schema_id is not None:
                schema = await self._require_schema(project_id, schema_id)
                if schema.archived_at is not None:
                    raise ConflictError(
                        f"Cannot record runs using archived evaluation schema '{schema.id}'."
                    )
                resolved_version = (
                    schema_version
                    if schema_version is not None
                    else schema.latest_version
                )
                if schema_version is not None or request.eval_scores is not None:
                    version_record = await self._uow.evaluations.get_schema_version(
                        project_id, schema.id, resolved_version
                    )
                    if version_record is None:
                        raise NotFoundError(
                            f"Evaluation schema version {resolved_version} not found."
                        )
                    if request.eval_scores is not None:
                        validate_eval_scores_against_schema(
                            request.eval_scores, version_record.fields
                        )

            try:
                run = await self._uow.evaluations.create_run(
                    project_id=project_id,
                    prompt_version_id=prompt_version_id,
                    experiment_id=experiment_id,
                    source=request.source,
                    status=request.status,
                    model=request.model,
                    latency_ms=request.latency_ms,
                    input_tokens=request.input_tokens,
                    output_tokens=request.output_tokens,
                    cost_micros=request.cost_micros,
                    evaluation_schema_id=schema_id,
                    evaluation_schema_version=resolved_version,
                    api_key_id=context.api_key_id if context is not None else None,
                    user_id=context.user_id if context is not None else None,
                    error_code=request.error_code,
                    eval_scores=request.eval_scores,
                    input_variables=request.input_variables,
                    raw_output=request.raw_output,
                    created_at=self._clock.now(),
                    idempotency_key=normalized_key,
                    request_hash=request_hash,
                )
            except DuplicateEntityError as exc:
                if (
                    normalized_key is not None
                    and request_hash is not None
                    and exc.constraint == "pk_run_idempotency_keys"
                ):
                    entry = await self._uow.evaluations.get_run_by_idempotency_key(
                        project_id, normalized_key
                    )
                    if entry is not None:
                        existing, stored_hash = entry
                        response = self._resolve_idempotent_replay(
                            existing, stored_hash, request_hash, project_id
                        )
                        logger.info(
                            "Prompt run concurrent idempotent replay: project_id=%s run_id=%s",
                            project_id,
                            existing.id,
                        )
                        return response, False
                raise ConflictError(str(exc)) from exc

        logger.info(
            "Prompt run recorded: project_id=%s run_id=%s prompt_version_id=%s status=%s source=%s model=%s",
            project_id,
            run.id,
            prompt_version_id,
            run.status,
            run.source,
            run.model,
        )
        return self._to_run_response(run), True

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
    ) -> CursorPaginatedResponse[RunResponse]:
        project_id = validate_uuid(project_id, "Project ID")
        if prompt_name is not None:
            prompt_name = validate_non_blank_str(prompt_name, "Prompt name")
        if prompt_version_id is not None:
            prompt_version_id = validate_uuid(prompt_version_id, "Prompt version ID")
        if experiment_id is not None:
            experiment_id = validate_uuid(experiment_id, "Experiment ID")
        if model is not None:
            model = validate_non_blank_str(model, "Model")
        if status is not None and status not in VALID_RUN_STATUSES:
            raise BadRequestError(f"Invalid run status '{status}'.")
        if source is not None and source not in VALID_RUN_SOURCES:
            raise BadRequestError(f"Invalid run source '{source}'.")
        if evaluation_schema_id is not None:
            evaluation_schema_id = validate_uuid(
                evaluation_schema_id, "Evaluation schema ID"
            )
        cursor = self._validate_cursor(cursor)
        limit = self._validate_limit(limit)

        async with self._uow:
            if evaluation_schema_id is not None:
                await self._require_schema(project_id, evaluation_schema_id)
            if experiment_id is not None:
                if (
                    await self._uow.experiments.get_experiment(
                        project_id, experiment_id
                    )
                    is None
                ):
                    raise NotFoundError(
                        f"Experiment '{experiment_id}' not found in project '{project_id}'."
                    )
            try:
                runs, next_cursor = await self._uow.evaluations.list_runs(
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
            except ValueError as exc:
                raise BadRequestError(str(exc)) from exc

        return CursorPaginatedResponse(
            items=[self._to_run_response(run) for run in runs],
            next_cursor=next_cursor,
        )

    async def get_run(self, project_id: UUID, run_id: UUID) -> RunResponse:
        project_id = validate_uuid(project_id, "Project ID")
        run_id = validate_uuid(run_id, "Run ID")

        async with self._uow:
            run = await self._require_run(project_id, run_id)
        return self._to_run_response(run)

    async def get_run_payload(
        self, project_id: UUID, run_id: UUID
    ) -> RunPayloadResponse:
        project_id = validate_uuid(project_id, "Project ID")
        run_id = validate_uuid(run_id, "Run ID")

        async with self._uow:
            run = await self._require_run(project_id, run_id)
            if self._clock.now() >= run.created_at + self._payload_retention:
                logger.warning(
                    "Run payload expired: project_id=%s run_id=%s",
                    project_id,
                    run_id,
                )
                raise GoneError(
                    f"Payload for run '{run_id}' has expired.",
                    code="PAYLOAD_EXPIRED",
                )
            payload = await self._uow.evaluations.get_run_payload(
                project_id,
                run_id,
            )

        if payload is None:
            logger.warning(
                "Run payload missing: project_id=%s run_id=%s",
                project_id,
                run_id,
            )
            raise NotFoundError(
                f"Payload for run '{run_id}' not found in project '{project_id}'."
            )
        return RunPayloadResponse(
            run_id=payload.run_id,
            created_at=payload.created_at,
            input_variables=payload.input_variables,
            raw_output=payload.raw_output,
        )
